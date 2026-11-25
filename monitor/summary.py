"""Formatting module for periodic monitoring summaries."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from monitor.docker_monitor import ContainerStatus
from monitor.events import MonitoringEvent
from monitor.health import ServiceStatus
from monitor.resources import ResourceStatus


@dataclass
class MonitoringReport:
    """Consolidated snapshot of health checks and session metrics."""
    timestamp: datetime
    iteration: int
    uptime_seconds: float
    services: Dict[str, ServiceStatus]
    containers: Dict[str, ContainerStatus]
    resources: ResourceStatus
    total_failure_events: int
    recent_events: List[MonitoringEvent] = field(default_factory=list)

    @property
    def healthy_services_count(self) -> int:
        return sum(1 for s in self.services.values() if s.healthy)

    @property
    def unhealthy_services_count(self) -> int:
        return sum(1 for s in self.services.values() if not s.healthy)


def format_summary(report: MonitoringReport) -> str:
    """Generate a clean, structured terminal summary string."""
    uptime_str = str(timedelta(seconds=int(report.uptime_seconds)))
    ts_str = report.timestamp.strftime("%Y-%m-%d %H:%M:%S")

    divider = "=" * 80
    sub_divider = "-" * 80

    lines = [
        divider,
        f"                 AutoSRE Health Monitoring Subsystem v0.2",
        divider,
        f" Timestamp: {ts_str} | Session Uptime: {uptime_str} | Cycle: #{report.iteration}",
        sub_divider,
        f" [1] Application & Database Services [{report.healthy_services_count} Healthy | {report.unhealthy_services_count} Unhealthy]",
    ]

    for name, s in report.services.items():
        tag = "[HEALTHY]" if s.healthy else "[UNHEALTHY]"
        latency_info = f"(latency: {s.latency_ms:.1f}ms)" if s.latency_ms is not None else ""
        err_info = f" - Error: {s.error}" if s.error else ""
        lines.append(f"   • {name:<18} : {tag:<11} {latency_info}{err_info}")

    lines.append(sub_divider)
    lines.append(" [2] Docker Containers")
    if not report.containers:
        lines.append("   • (no containers configured)")
    else:
        for cname, c in report.containers.items():
            if c.running:
                tag = "[RUNNING]"
            elif c.status == "docker_unavailable":
                tag = "[UNAVAILABLE]"
            elif c.status == "not_found":
                tag = "[NOT FOUND]"
            else:
                tag = f"[{c.status.upper()}]"

            restarts_info = f"(restarts: {c.restart_count})" if c.restart_count > 0 else ""
            err_info = f" ({c.details.get('error', '')})" if c.details.get("error") else ""
            lines.append(f"   • {cname:<18} : {tag:<13} {restarts_info}{err_info}")

    lines.append(sub_divider)
    lines.append(" [3] System Resources")
    res = report.resources
    cpu_tag = "[WARN]" if res.cpu_warning else "[OK]  "
    mem_tag = "[WARN]" if res.memory_warning else "[OK]  "
    disk_tag = "[WARN]" if res.disk_warning else "[OK]  "

    lines.append(
        f"   • CPU Utilisation   : {cpu_tag} {res.cpu_percent:>5.1f}%"
    )
    lines.append(
        f"   • RAM Utilisation   : {mem_tag} {res.memory_percent:>5.1f}% "
        f"[{res.memory_used_gb:.2f} GB / {res.memory_total_gb:.2f} GB]"
    )
    lines.append(
        f"   • Disk Utilisation  : {disk_tag} {res.disk_percent:>5.1f}% "
        f"[{res.disk_used_gb:.2f} GB / {res.disk_total_gb:.2f} GB]"
    )

    lines.append(sub_divider)
    lines.append(" [4] Session Metrics")
    lines.append(f"   • Total Failure Events Detected : {report.total_failure_events}")
    recent = report.recent_events[-3:] if report.recent_events else []
    if recent:
        lines.append("   • Recent Logged Events:")
        for ev in recent:
            lines.append(f"       - [{ev.severity.value}] [{ev.event_type.value}] {ev.service}: {ev.description}")
    else:
        lines.append("   • Recent Logged Events: None (all systems nominal)")

    lines.append(divider)
    return "\n".join(lines)
