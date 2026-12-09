"""Live telemetry aggregation and incident queries for the ARES web dashboard."""
import json
import os
import platform
import shutil
import subprocess
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence
import psutil
from agents.diagnosis import DiagnosisAgent
from agents.orchestrator import AutoHealOrchestrator
from app.config import Config
from app.db import check_db_health
from monitor.config import MonitorConfig
from monitor.docker_monitor import ContainerStatus
from monitor.health import ServiceStatus
from monitor.resources import ResourceStatus
from monitor.summary import MonitoringReport

DEFAULT_CONTAINERS = ("ares-web", "ares-postgres")
DEFAULT_INCIDENT_HISTORY_FILE = "logs/incident_history.json"
AGENT_EVENT_TYPES = {
    "DIAGNOSIS_COMPLETED",
    "REMEDIATION_ATTEMPTED",
    "REMEDIATION_SUCCEEDED",
    "REMEDIATION_FAILED",
    "REMEDIATION_SKIPPED",
}
_DAEMON_UNREACHABLE_MARKERS = (
    "cannot connect",
    "is the docker daemon running",
    "error during connect",
    "failed to connect to the docker api",
    "dockerdesktoplinuxengine",
    "pipe/docker_engine",
)


def _default_disk_path() -> str:
    """Return the root filesystem path for the active OS."""
    return "C:\\" if platform.system().lower() == "windows" else "/"


def sample_host_resources(
    cpu_threshold: float = 80.0,
    memory_threshold: float = 85.0,
    disk_threshold: float = 90.0,
    disk_path: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Sample live host CPU, RAM, and disk utilization using psutil."""
    cpu_pct = round(float(psutil.cpu_percent(interval=0.1)), 1)
    mem = psutil.virtual_memory()
    mem_pct = round(float(mem.percent), 1)
    mem_used_gb = round(mem.used / (1024 ** 3), 2)
    mem_total_gb = round(mem.total / (1024 ** 3), 2)

    target_disk = disk_path or _default_disk_path()
    try:
        disk = psutil.disk_usage(target_disk)
        disk_pct = round(float(disk.percent), 1)
        disk_used_gb = round(disk.used / (1024 ** 3), 2)
        disk_total_gb = round(disk.total / (1024 ** 3), 2)
    except Exception:
        disk_pct = 0.0
        disk_used_gb = 0.0
        disk_total_gb = 0.0

    return {
        "cpu": {
            "percent": cpu_pct,
            "threshold": cpu_threshold,
            "warning": cpu_pct >= cpu_threshold,
        },
        "memory": {
            "percent": mem_pct,
            "threshold": memory_threshold,
            "warning": mem_pct >= memory_threshold,
            "used_gb": mem_used_gb,
            "total_gb": mem_total_gb,
        },
        "disk": {
            "percent": disk_pct,
            "threshold": disk_threshold,
            "warning": disk_pct >= disk_threshold,
            "used_gb": disk_used_gb,
            "total_gb": disk_total_gb,
        },
    }


def _inspect_single_container(
    container_name: str,
    command_runner: Callable[..., subprocess.CompletedProcess],
) -> Dict[str, Any]:
    """Inspect one Docker container and normalize daemon/missing-container errors."""
    try:
        res = command_runner(
            ["docker", "inspect", container_name],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res.returncode != 0:
            err = res.stderr.strip()
            err_lower = err.lower()
            is_daemon_err = any(marker in err_lower for marker in _DAEMON_UNREACHABLE_MARKERS)
            return {
                "name": container_name,
                "running": False,
                "status": "docker_unavailable" if is_daemon_err else "not_found",
                "state": "daemon_unreachable" if is_daemon_err else "not_found",
                "restart_count": 0,
                "exit_code": None,
                "error": err or None,
            }

        data = json.loads(res.stdout)
        if not data or not isinstance(data, list):
            return {
                "name": container_name,
                "running": False,
                "status": "not_found",
                "state": "invalid_inspect_payload",
                "restart_count": 0,
                "exit_code": None,
                "error": "Invalid docker inspect payload",
            }

        info = data[0]
        state_info = info.get("State", {})
        status_str = state_info.get("Status", "unknown")
        return {
            "name": container_name,
            "running": bool(state_info.get("Running", False)),
            "status": status_str,
            "state": status_str,
            "restart_count": int(info.get("RestartCount", 0)),
            "exit_code": state_info.get("ExitCode"),
            "error": None,
        }
    except subprocess.TimeoutExpired:
        return {
            "name": container_name,
            "running": False,
            "status": "docker_unavailable",
            "state": "timeout",
            "restart_count": 0,
            "exit_code": None,
            "error": "Docker command timed out",
        }
    except Exception as exc:
        return {
            "name": container_name,
            "running": False,
            "status": "docker_unavailable",
            "state": "error",
            "restart_count": 0,
            "exit_code": None,
            "error": str(exc),
        }


def inspect_docker_containers(
    container_names: Optional[Sequence[str]] = None,
    command_runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Inspect configured Docker containers via CLI."""
    targets = list(container_names or DEFAULT_CONTAINERS)
    if shutil.which("docker") is None:
        return {
            name: {
                "name": name,
                "running": False,
                "status": "docker_unavailable",
                "state": "docker_not_installed",
                "restart_count": 0,
                "exit_code": None,
                "error": "Docker CLI not found in PATH",
            }
            for name in targets
        }

    runner = command_runner or subprocess.run
    return {name: _inspect_single_container(name, runner) for name in targets}


def load_incidents(incident_file: str = DEFAULT_INCIDENT_HISTORY_FILE) -> List[Dict[str, Any]]:
    """Load structured JSON incident records safely from disk."""
    if not incident_file or not os.path.exists(incident_file):
        return []
    try:
        with open(incident_file, "r", encoding="utf-8") as handle:
            content = handle.read().strip()
        if not content:
            return []
        data = json.loads(content)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def query_incidents(
    incident_file: str = DEFAULT_INCIDENT_HISTORY_FILE,
    *,
    severity: Optional[str] = None,
    service: Optional[str] = None,
    search: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Filter and return incident records ordered newest-first."""
    if limit is not None and limit <= 0:
        return []

    records = list(reversed(load_incidents(incident_file)))

    if severity:
        sev_norm = severity.strip().upper()
        if sev_norm and sev_norm != "ALL":
            records = [r for r in records if str(r.get("severity", "")).upper() == sev_norm]

    if service:
        svc_norm = service.strip().lower()
        records = [r for r in records if svc_norm in str(r.get("affected_service", "")).lower()]

    if search:
        q_norm = search.strip().lower()
        records = [
            r for r in records
            if q_norm in str(r.get("affected_service", "")).lower()
            or q_norm in str(r.get("event_type", "")).lower()
            or q_norm in str(r.get("description", "")).lower()
            or q_norm in str(r.get("severity", "")).lower()
        ]

    if limit is not None:
        return records[:limit]
    return records


def _build_finding(
    db_healthy: bool,
    db_error: Optional[str],
    app_config: Config,
    resources: Dict[str, Dict[str, Any]],
    containers: Dict[str, Dict[str, Any]],
    critical_incidents: int,
) -> str:
    """Summarize the single highest-priority finding in plain operational terms."""
    issues = []
    if not db_healthy:
        issues.append(f"PostgreSQL unreachable at {app_config.DB_HOST}:{app_config.DB_PORT}")

    warn_names = [label for label, key in (("CPU", "cpu"), ("Memory", "memory"), ("Disk", "disk")) if resources[key]["warning"]]
    if warn_names:
        issues.append(f"{', '.join(warn_names)} above warning threshold")

    stopped = [c["name"] for c in containers.values() if c["status"] in ("exited", "dead")]
    if stopped:
        issues.append(f"Stopped container(s): {', '.join(stopped)}")

    if issues:
        detail = f" · {critical_incidents} critical in history" if critical_incidents else ""
        return f"{'; '.join(issues)}{detail}"

    if critical_incidents:
        return f"All monitored services healthy · {critical_incidents} historical critical incident(s) logged"
    return "All monitored targets healthy · 0 critical incidents logged"


def _summarize_agents_state(
    *,
    now: datetime,
    services: List[Dict[str, Any]],
    containers_map: Dict[str, Dict[str, Any]],
    resources: Dict[str, Dict[str, Any]],
    all_incidents: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute live DiagnosisAgent finding and recent agent remediation activity."""
    svc_objs = {
        s["name"]: ServiceStatus(
            name=s["name"],
            healthy=bool(s["healthy"]),
            status=str(s["status"]),
            latency_ms=s.get("latency_ms"),
            error=s.get("error"),
        )
        for s in services
    }
    container_objs = {
        name: ContainerStatus(
            name=name,
            running=bool(c.get("running", False)),
            status=str(c.get("status", "unknown")),
            state=str(c.get("state", "unknown")),
            restart_count=int(c.get("restart_count", 0)),
            exit_code=c.get("exit_code"),
        )
        for name, c in containers_map.items()
    }
    res_obj = ResourceStatus(
        cpu_percent=float(resources["cpu"]["percent"]),
        cpu_warning=bool(resources["cpu"]["warning"]),
        memory_percent=float(resources["memory"]["percent"]),
        memory_warning=bool(resources["memory"]["warning"]),
        memory_used_gb=float(resources["memory"]["used_gb"]),
        memory_total_gb=float(resources["memory"]["total_gb"]),
        disk_percent=float(resources["disk"]["percent"]),
        disk_warning=bool(resources["disk"]["warning"]),
        disk_used_gb=float(resources["disk"]["used_gb"]),
        disk_total_gb=float(resources["disk"]["total_gb"]),
    )
    report = MonitoringReport(
        timestamp=now,
        iteration=1,
        uptime_seconds=0.0,
        services=svc_objs,
        containers=container_objs,
        resources=res_obj,
        total_failure_events=0,
    )
    live_finding = DiagnosisAgent().diagnose(report, log_finding=False).to_dict()

    agent_events = [r for r in all_incidents if str(r.get("event_type", "")) in AGENT_EVENT_TYPES]
    succeeded = sum(1 for r in agent_events if r.get("event_type") == "REMEDIATION_SUCCEEDED")
    failed = sum(1 for r in agent_events if r.get("event_type") == "REMEDIATION_FAILED")
    skipped = sum(1 for r in agent_events if r.get("event_type") == "REMEDIATION_SKIPPED")
    diagnoses = sum(1 for r in agent_events if r.get("event_type") == "DIAGNOSIS_COMPLETED")
    last_remediation = next(
        (r for r in agent_events if str(r.get("event_type", "")).startswith("REMEDIATION_")),
        None,
    )

    return {
        "live_diagnosis": live_finding,
        "counts": {
            "diagnoses": diagnoses,
            "remediations_succeeded": succeeded,
            "remediations_failed": failed,
            "remediations_skipped": skipped,
        },
        "guardrails": {
            "allowed_targets": ["postgres", "flask"],
            "allowed_actions": ["start_service", "restart_service"],
            "max_retries": 3,
            "cooldown_seconds": 10,
        },
        "last_remediation": last_remediation,
        "recent_actions": agent_events[:5],
    }


def run_agents_cycle(
    app_config: Optional[Config] = None,
    *,
    version: str = "0.1.0",
    incident_file: Optional[str] = None,
    probe_history: Optional[Deque[Dict[str, Any]]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute one closed-loop Monitor -> Diagnose -> Remediate cycle and return updated snapshot."""
    cfg = app_config or Config()
    target_incident_file = (
        incident_file
        or os.getenv("MONITOR_INCIDENT_HISTORY_FILE")
        or DEFAULT_INCIDENT_HISTORY_FILE
    )
    mon_cfg = MonitorConfig.from_env()
    mon_cfg.db_host = cfg.DB_HOST
    mon_cfg.db_port = cfg.DB_PORT
    mon_cfg.db_name = cfg.DB_NAME
    mon_cfg.db_user = cfg.DB_USER
    mon_cfg.db_password = cfg.DB_PASSWORD
    mon_cfg.flask_url = f"http://127.0.0.1:{cfg.PORT}/health"
    mon_cfg.incident_history_file = target_incident_file

    orchestrator = AutoHealOrchestrator(config=mon_cfg, dry_run=dry_run)
    cycle = orchestrator.run_once()
    snapshot = collect_dashboard_snapshot(
        cfg,
        version=version,
        incident_file=target_incident_file,
        probe_history=probe_history,
        record_probe=True,
    )
    return {
        "diagnosis": cycle.diagnosis.to_dict(),
        "remediation": cycle.remediation.to_dict() if cycle.remediation is not None else None,
        "snapshot": snapshot,
    }


def collect_dashboard_snapshot(
    app_config: Optional[Config] = None,
    *,
    version: str = "0.1.0",
    incident_file: Optional[str] = None,
    probe_history: Optional[Deque[Dict[str, Any]]] = None,
    record_probe: bool = False,
) -> Dict[str, Any]:
    """Gather current Flask, PostgreSQL, Docker, host resource, and incident telemetry."""
    cfg = app_config or Config()
    target_incident_file = (
        incident_file
        or os.getenv("MONITOR_INCIDENT_HISTORY_FILE")
        or DEFAULT_INCIDENT_HISTORY_FILE
    )

    now = datetime.now()
    db_health = check_db_health(cfg)
    db_healthy = db_health.get("status") == "healthy"
    db_latency = db_health.get("latency_ms")

    services = [
        {
            "name": "flask_app",
            "label": "Flask API Server",
            "endpoint": f"http://localhost:{cfg.PORT}/health",
            "healthy": True,
            "status": "healthy",
            "latency_ms": 0.5,
            "error": None,
        },
        {
            "name": "postgresql",
            "label": "PostgreSQL Database",
            "endpoint": f"{cfg.DB_HOST}:{cfg.DB_PORT}/{cfg.DB_NAME}",
            "healthy": db_healthy,
            "status": "healthy" if db_healthy else "unhealthy",
            "latency_ms": db_latency,
            "error": db_health.get("error"),
        },
    ]

    containers_map = inspect_docker_containers()
    containers = list(containers_map.values())
    resources = sample_host_resources()

    all_incidents = query_incidents(target_incident_file)
    critical_count = sum(1 for r in all_incidents if str(r.get("severity", "")).upper() == "CRITICAL")
    warning_count = sum(1 for r in all_incidents if str(r.get("severity", "")).upper() == "WARNING")
    info_count = sum(1 for r in all_incidents if str(r.get("severity", "")).upper() == "INFO")

    if probe_history is not None and record_probe:
        probe_history.append({
            "label": now.strftime("%H:%M:%S"),
            "timestamp": now.isoformat(timespec="seconds"),
            "cpu_percent": resources["cpu"]["percent"],
            "memory_percent": resources["memory"]["percent"],
            "db_latency_ms": db_latency,
            "db_healthy": db_healthy,
        })

    healthy_services = sum(1 for s in services if s["healthy"])
    running_containers = sum(1 for c in containers if c["running"])
    has_warnings = any(resources[k]["warning"] for k in ("cpu", "memory", "disk"))
    overall_status = "degraded" if (not db_healthy or has_warnings) else "healthy"

    finding = _build_finding(
        db_healthy=db_healthy,
        db_error=db_health.get("error"),
        app_config=cfg,
        resources=resources,
        containers=containers_map,
        critical_incidents=critical_count,
    )
    agents_state = _summarize_agents_state(
        now=now,
        services=services,
        containers_map=containers_map,
        resources=resources,
        all_incidents=all_incidents,
    )

    return {
        "overall_status": overall_status,
        "finding": finding,
        "checked_at": now.isoformat(timespec="seconds"),
        "checked_label": now.strftime("%Y-%m-%d %H:%M:%S"),
        "app": {
            "service": "ARES",
            "version": version,
            "env": cfg.FLASK_ENV,
            "db_host": cfg.DB_HOST,
            "db_port": cfg.DB_PORT,
            "db_name": cfg.DB_NAME,
        },
        "summary": {
            "healthy_services": healthy_services,
            "total_services": len(services),
            "running_containers": running_containers,
            "total_containers": len(containers),
            "total_incidents": len(all_incidents),
            "critical_incidents": critical_count,
            "warning_incidents": warning_count,
            "info_incidents": info_count,
        },
        "services": services,
        "containers": containers,
        "resources": resources,
        "agents": agents_state,
        "incidents": all_incidents,
        "probe_history": list(probe_history) if probe_history is not None else [],
    }
