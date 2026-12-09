"""Event logging and tracking for AutoSRE monitoring."""
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from monitor.incident_history import IncidentHistory


class Severity(str, Enum):
    """Event severity levels."""
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class EventType(str, Enum):
    """Monitoring event types."""
    # Service events
    SERVICE_DOWN = "SERVICE_DOWN"
    SERVICE_RECOVERED = "SERVICE_RECOVERED"

    # Container events
    CONTAINER_STOPPED = "CONTAINER_STOPPED"
    CONTAINER_RECOVERED = "CONTAINER_RECOVERED"
    CONTAINER_RESTARTED = "CONTAINER_RESTARTED"

    # System resource events
    RESOURCE_WARNING = "RESOURCE_WARNING"
    RESOURCE_NORMAL = "RESOURCE_NORMAL"

    # System lifecycle
    MONITOR_LIFECYCLE = "MONITOR_LIFECYCLE"

    # Diagnosis & Remediation agent events
    DIAGNOSIS_COMPLETED = "DIAGNOSIS_COMPLETED"
    REMEDIATION_ATTEMPTED = "REMEDIATION_ATTEMPTED"
    REMEDIATION_SUCCEEDED = "REMEDIATION_SUCCEEDED"
    REMEDIATION_FAILED = "REMEDIATION_FAILED"
    REMEDIATION_SKIPPED = "REMEDIATION_SKIPPED"


@dataclass
class MonitoringEvent:
    """Represents a discrete monitoring event."""
    timestamp: datetime
    service: str
    event_type: EventType
    severity: Severity
    description: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_log_line(self) -> str:
        """Format the event as a structured log line."""
        ts_str = self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        return (
            f"{ts_str} [{self.severity.value}] [{self.event_type.value}] "
            f"[{self.service}] {self.description}"
        )


class EventLogger:
    """Manages dedicated event logging, history tracking, and failure counters."""

    def __init__(
        self,
        log_file: str = "logs/monitor.log",
        incident_history: Optional[IncidentHistory] = None,
    ):
        self.log_file = log_file
        self.incident_history = incident_history
        self.events: List[MonitoringEvent] = []
        self.total_failure_events: int = 0
        self._ensure_log_dir()

    def _ensure_log_dir(self) -> None:
        """Create the parent directory for the log file if it does not exist."""
        log_dir = os.path.dirname(self.log_file)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)

    def log_event(
        self,
        service: str,
        event_type: EventType,
        severity: Severity,
        description: str,
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ) -> MonitoringEvent:
        """Record and persist a monitoring event."""
        if timestamp is None:
            timestamp = datetime.now()

        event = MonitoringEvent(
            timestamp=timestamp,
            service=service,
            event_type=event_type,
            severity=severity,
            description=description,
            details=details or {},
        )

        self.events.append(event)

        # Count failures for metrics (WARNING or CRITICAL)
        if severity in (Severity.WARNING, Severity.CRITICAL):
            self.total_failure_events += 1

        # Write to dedicated log file
        self._write_to_file(event)

        # Append to structured JSON incident history if enabled
        if self.incident_history is not None:
            self.incident_history.record_incident(
                affected_service=service,
                event_type=event_type.value,
                severity=severity.value,
                description=description,
                timestamp=timestamp,
                details=details,
            )

        return event

    def _write_to_file(self, event: MonitoringEvent) -> None:
        """Append the formatted event to the log file."""
        self._ensure_log_dir()
        line = event.to_log_line() + "\n"
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(line)

    def get_recent_events(self, limit: int = 10) -> List[MonitoringEvent]:
        """Return the most recent N events."""
        return self.events[-limit:]
