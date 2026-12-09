"""Rule-Based Diagnosis Agent for ARES.

Inspects live monitoring snapshots (services, containers, host resources)
alongside structured JSON incident history to identify root causes—including
distinguishing cascading Flask /health 503 failures caused by PostgreSQL outages.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from monitor.events import EventLogger, EventType, Severity
from monitor.incident_history import IncidentHistory
from monitor.summary import MonitoringReport


@dataclass
class DiagnosisFinding:
    """Structured root-cause diagnosis produced by the DiagnosisAgent."""

    issue_type: str
    severity: str
    summary: str
    root_cause_service: Optional[str] = None
    target_service: Optional[str] = None  # Canonical remediation target ('postgres', 'flask')
    recommended_action: str = "none"  # 'none', 'start_service', 'restart_service', 'manual_inspection'
    affected_services: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def requires_remediation(self) -> bool:
        """Return True when the diagnosis recommends an automated recovery action."""
        return self.recommended_action in ("start_service", "restart_service") and bool(self.target_service)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize finding into a plain dictionary."""
        return asdict(self)


class DiagnosisAgent:
    """Deterministic rule-based triage agent for ARES infrastructure incidents."""

    def __init__(
        self,
        incident_history: Optional[IncidentHistory] = None,
        event_logger: Optional[EventLogger] = None,
    ):
        self.incident_history = incident_history
        self.event_logger = event_logger
        self._last_logged_signature: Optional[tuple] = None

    def _recent_service_incidents(self, service_name: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Fetch recent persisted incident records related to a service."""
        if self.incident_history is None:
            return []
        records = self.incident_history.get_records()
        matching = [
            r for r in records
            if service_name in str(r.get("affected_service", "")).lower()
        ]
        return matching[-limit:]

    @staticmethod
    def _is_container_stopped(report: MonitoringReport, container_name: str) -> bool:
        """Return True when Docker reports a container exists but is not running."""
        container = report.containers.get(container_name)
        return container is not None and container.status in ("exited", "dead", "stopped")

    @staticmethod
    def _is_cascading_db_failure(flask_status) -> bool:
        """Return True if Flask /health failed specifically because PostgreSQL is disconnected."""
        if flask_status is None or flask_status.healthy:
            return False
        payload = (flask_status.details or {}).get("payload", {})
        db_info = payload.get("database", {}) if isinstance(payload, dict) else {}
        if isinstance(db_info, dict) and db_info.get("status") == "unhealthy":
            return True
        status_code = (flask_status.details or {}).get("status_code")
        return status_code == 503

    def _choose_recovery_action(self, error_text: Optional[str], container_stopped: bool) -> str:
        """Decide between starting a stopped process/container or restarting a degraded one."""
        if container_stopped:
            return "start_service"
        err_lower = (error_text or "").lower()
        if "connection refused" in err_lower or "failed to establish a new connection" in err_lower:
            return "start_service"
        return "restart_service"

    def diagnose(self, report: MonitoringReport, *, log_finding: bool = True) -> DiagnosisFinding:
        """Analyze a MonitoringReport and recent incident history to identify root cause."""
        pg_status = report.services.get("postgresql")
        flask_status = report.services.get("flask_app")

        pg_unhealthy = pg_status is not None and not pg_status.healthy
        pg_container_stopped = self._is_container_stopped(report, "ares-postgres")
        flask_unhealthy = flask_status is not None and not flask_status.healthy
        flask_container_stopped = self._is_container_stopped(report, "ares-web")

        finding: DiagnosisFinding

        # Rule 1 (Highest Priority): PostgreSQL outage is root cause (even if Flask /health also returns 503)
        if pg_unhealthy or pg_container_stopped:
            affected = ["postgresql"]
            cascading = self._is_cascading_db_failure(flask_status)
            if flask_unhealthy:
                affected.append("flask_app")

            pg_error = pg_status.error if pg_status else "PostgreSQL container stopped"
            action = self._choose_recovery_action(pg_error, pg_container_stopped)
            issue_type = "CASCADING_APP_FAILURE" if cascading else "DATABASE_OUTAGE"
            summary = (
                "PostgreSQL outage is causing cascading Flask /health 503 failure; remediate PostgreSQL first."
                if cascading
                else f"PostgreSQL database is unreachable ({pg_error or 'container stopped'})."
            )
            finding = DiagnosisFinding(
                issue_type=issue_type,
                severity=Severity.CRITICAL.value,
                summary=summary,
                root_cause_service="postgresql",
                target_service="postgres",
                recommended_action=action,
                affected_services=affected,
                evidence={
                    "postgresql_error": pg_error,
                    "postgresql_container_stopped": pg_container_stopped,
                    "flask_cascading_503": cascading,
                    "recent_history_count": len(self._recent_service_incidents("postgresql")),
                },
            )

        # Rule 2: Flask outage while PostgreSQL is healthy
        elif flask_unhealthy or flask_container_stopped:
            flask_error = flask_status.error if flask_status else "Flask container stopped"
            action = self._choose_recovery_action(flask_error, flask_container_stopped)
            finding = DiagnosisFinding(
                issue_type="APP_OUTAGE",
                severity=Severity.CRITICAL.value,
                summary=f"Flask web application is down while PostgreSQL is healthy ({flask_error}).",
                root_cause_service="flask_app",
                target_service="flask",
                recommended_action=action,
                affected_services=["flask_app"],
                evidence={
                    "flask_error": flask_error,
                    "flask_container_stopped": flask_container_stopped,
                    "recent_history_count": len(self._recent_service_incidents("flask")),
                },
            )

        # Rule 3: System resource warnings (no destructive automated remediation)
        elif report.resources.has_warnings:
            warnings = []
            if report.resources.cpu_warning:
                warnings.append(f"CPU {report.resources.cpu_percent:.1f}%")
            if report.resources.memory_warning:
                warnings.append(f"Memory {report.resources.memory_percent:.1f}%")
            if report.resources.disk_warning:
                warnings.append(f"Disk {report.resources.disk_percent:.1f}%")

            finding = DiagnosisFinding(
                issue_type="RESOURCE_PRESSURE",
                severity=Severity.WARNING.value,
                summary=f"Host resource threshold exceeded ({', '.join(warnings)}); manual inspection advised.",
                root_cause_service="system:resources",
                target_service=None,
                recommended_action="manual_inspection",
                affected_services=["system:resources"],
                evidence={
                    "cpu_percent": report.resources.cpu_percent,
                    "memory_percent": report.resources.memory_percent,
                    "disk_percent": report.resources.disk_percent,
                },
            )

        # Rule 4: All systems nominal
        else:
            self._last_logged_signature = None
            return DiagnosisFinding(
                issue_type="HEALTHY",
                severity=Severity.INFO.value,
                summary="All monitored services and host resources are operating normally.",
                root_cause_service=None,
                target_service=None,
                recommended_action="none",
                affected_services=[],
                evidence={},
            )

        signature = (finding.issue_type, finding.root_cause_service, finding.recommended_action)
        if log_finding and self.event_logger is not None and signature != self._last_logged_signature:
            self._last_logged_signature = signature
            self.event_logger.log_event(
                service=finding.root_cause_service or "ares_diagnosis",
                event_type=EventType.DIAGNOSIS_COMPLETED,
                severity=Severity(finding.severity),
                description=f"[{finding.issue_type}] {finding.summary} (action={finding.recommended_action})",
                details=finding.evidence,
            )

        return finding
