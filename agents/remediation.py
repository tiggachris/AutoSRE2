"""Safe Playbook-Based Remediation Agent for ARES.

Executes allowlisted recovery actions (start/restart) against authorized ARES
services via FailureInjector controllers, enforces cooldown and max-retry
guardrails, verifies recovery using ServiceHealthChecker, and logs audit events.
"""
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Callable, Dict, Optional
from agents.diagnosis import DiagnosisFinding
from failure_injector import FailureInjector, SafeguardViolationError, validate_target
from monitor.config import MonitorConfig
from monitor.events import EventLogger, EventType, Severity
from monitor.health import ServiceHealthChecker, ServiceStatus

ALLOWED_REMEDIATION_ACTIONS = {"start_service", "restart_service"}


@dataclass
class RemediationResult:
    """Outcome of a remediation attempt or guardrail decision."""

    executed: bool
    action: str
    target_service: Optional[str]
    success: bool
    verified_healthy: bool
    message: str
    dry_run: bool = False
    escalated: bool = False
    skipped_reason: Optional[str] = None
    attempts_used: int = 0
    verification_latency_ms: Optional[float] = None
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> Dict[str, object]:
        """Serialize remediation result to dictionary."""
        return asdict(self)


class RemediationAgent:
    """Executes safe, verifiable service remediation with retry and cooldown guardrails."""

    def __init__(
        self,
        config: Optional[MonitorConfig] = None,
        injector: Optional[FailureInjector] = None,
        health_checker: Optional[ServiceHealthChecker] = None,
        event_logger: Optional[EventLogger] = None,
        *,
        max_retries: int = 3,
        cooldown_seconds: float = 10.0,
        verification_attempts: int = 6,
        verification_delay: float = 1.0,
        dry_run: bool = False,
        clock: Optional[Callable[[], float]] = None,
        sleeper: Optional[Callable[[float], None]] = None,
    ):
        self.config = config or MonitorConfig()
        self.injector = injector or FailureInjector(mode="auto")
        self.health_checker = health_checker or ServiceHealthChecker(self.config)
        self.event_logger = event_logger

        self.max_retries = max_retries
        self.cooldown_seconds = cooldown_seconds
        self.verification_attempts = max(1, verification_attempts)
        self.verification_delay = max(0.0, verification_delay)
        self.dry_run = dry_run
        self._clock = clock or time.monotonic
        self._sleep = sleeper or time.sleep

        # Guardrail state keyed by canonical service ('postgres', 'flask')
        self._attempt_counts: Dict[str, int] = {}
        self._last_attempt_ts: Dict[str, float] = {}

    def reset_guardrails(self, canonical_target: Optional[str] = None) -> None:
        """Reset retry counters and cooldown timestamps."""
        if canonical_target is None:
            self._attempt_counts.clear()
            self._last_attempt_ts.clear()
        else:
            self._attempt_counts.pop(canonical_target, None)
            self._last_attempt_ts.pop(canonical_target, None)

    def _log(
        self,
        service: str,
        event_type: EventType,
        severity: Severity,
        description: str,
        details: Optional[Dict[str, object]] = None,
    ) -> None:
        """Emit an audit event if an EventLogger is attached."""
        if self.event_logger is not None:
            self.event_logger.log_event(
                service=service,
                event_type=event_type,
                severity=severity,
                description=description,
                details=details,
            )

    def _verify_recovery(self, canonical_target: str) -> ServiceStatus:
        """Poll ServiceHealthChecker until the target becomes healthy or attempts exhaust."""
        last_status = ServiceStatus(
            name="postgresql" if canonical_target == "postgres" else "flask_app",
            healthy=False,
            status="unhealthy",
            error="Verification did not run",
        )
        for idx in range(self.verification_attempts):
            if idx > 0 and self.verification_delay > 0:
                self._sleep(self.verification_delay)

            last_status = (
                self.health_checker.check_postgres()
                if canonical_target == "postgres"
                else self.health_checker.check_flask_app()
            )
            if last_status.healthy:
                return last_status
        return last_status

    def remediate(self, finding: DiagnosisFinding) -> RemediationResult:
        """Evaluate guardrails and apply the diagnosed remediation action safely."""
        if not finding.requires_remediation:
            return RemediationResult(
                executed=False,
                action=finding.recommended_action,
                target_service=finding.target_service,
                success=True,
                verified_healthy=(finding.issue_type == "HEALTHY"),
                skipped_reason="no_automated_action_required",
                message=f"No automated remediation needed ({finding.issue_type}).",
            )

        action = finding.recommended_action
        raw_target = finding.target_service or ""

        # Guardrail 1: Action allowlist
        if action not in ALLOWED_REMEDIATION_ACTIONS:
            msg = f"Action '{action}' is not in ALLOWED_REMEDIATION_ACTIONS."
            self._log(raw_target or "ares_remediation", EventType.REMEDIATION_SKIPPED, Severity.WARNING, msg)
            return RemediationResult(
                executed=False,
                action=action,
                target_service=raw_target or None,
                success=False,
                verified_healthy=False,
                skipped_reason="unauthorized_action",
                message=msg,
            )

        # Guardrail 2: Target allowlist (reuse FailureInjector safeguard)
        try:
            target_info = validate_target(raw_target)
        except SafeguardViolationError as exc:
            msg = str(exc).splitlines()[0]
            self._log(raw_target or "unknown", EventType.REMEDIATION_SKIPPED, Severity.CRITICAL, msg)
            return RemediationResult(
                executed=False,
                action=action,
                target_service=raw_target or None,
                success=False,
                verified_healthy=False,
                skipped_reason="safeguard_violation",
                message=msg,
            )

        canonical = target_info["canonical"]
        audit_service = "postgresql" if canonical == "postgres" else "flask_app"
        attempts_so_far = self._attempt_counts.get(canonical, 0)

        # Guardrail 3: Max retries -> escalate
        if attempts_so_far >= self.max_retries:
            msg = (
                f"Max remediation retries ({self.max_retries}) reached for '{canonical}'; "
                "escalating to manual intervention."
            )
            self._log(
                audit_service,
                EventType.REMEDIATION_SKIPPED,
                Severity.CRITICAL,
                msg,
                details={"attempts_used": attempts_so_far, "max_retries": self.max_retries},
            )
            return RemediationResult(
                executed=False,
                action=action,
                target_service=canonical,
                success=False,
                verified_healthy=False,
                escalated=True,
                attempts_used=attempts_so_far,
                skipped_reason="max_retries_exceeded",
                message=msg,
            )

        # Guardrail 4: Cooldown check
        now = self._clock()
        last_ts = self._last_attempt_ts.get(canonical)
        if last_ts is not None and (now - last_ts) < self.cooldown_seconds:
            remaining = round(self.cooldown_seconds - (now - last_ts), 1)
            msg = f"Cooldown active for '{canonical}' ({remaining}s remaining); skipping remediation."
            self._log(
                audit_service,
                EventType.REMEDIATION_SKIPPED,
                Severity.WARNING,
                msg,
                details={"cooldown_remaining_s": remaining},
            )
            return RemediationResult(
                executed=False,
                action=action,
                target_service=canonical,
                success=False,
                verified_healthy=False,
                attempts_used=attempts_so_far,
                skipped_reason="cooldown_active",
                message=msg,
            )

        # Guardrail 5: Dry-run simulation
        if self.dry_run:
            msg = f"[DRY-RUN] Would execute '{action}' on '{canonical}' ({target_info['container_name']})."
            self._log(audit_service, EventType.REMEDIATION_SKIPPED, Severity.INFO, msg)
            return RemediationResult(
                executed=False,
                action=action,
                target_service=canonical,
                success=True,
                verified_healthy=False,
                dry_run=True,
                attempts_used=attempts_so_far,
                skipped_reason="dry_run",
                message=msg,
            )

        # Execute remediation
        attempts_now = attempts_so_far + 1
        self._attempt_counts[canonical] = attempts_now
        self._last_attempt_ts[canonical] = now

        self._log(
            audit_service,
            EventType.REMEDIATION_ATTEMPTED,
            Severity.WARNING,
            f"Attempting '{action}' on '{canonical}' (attempt {attempts_now}/{self.max_retries})",
            details={"action": action, "attempt": attempts_now, "issue_type": finding.issue_type},
        )

        if action == "start_service":
            exec_ok, exec_msg = self.injector.start(canonical)
        else:
            exec_ok, exec_msg = self.injector.restart(canonical)

        if not exec_ok:
            msg = f"Remediation '{action}' on '{canonical}' failed: {exec_msg}"
            self._log(audit_service, EventType.REMEDIATION_FAILED, Severity.CRITICAL, msg)
            return RemediationResult(
                executed=True,
                action=action,
                target_service=canonical,
                success=False,
                verified_healthy=False,
                attempts_used=attempts_now,
                message=msg,
            )

        # Closed-loop post-remediation verification
        verify_status = self._verify_recovery(canonical)
        if verify_status.healthy:
            self._attempt_counts[canonical] = 0
            msg = (
                f"Remediation '{action}' succeeded and '{audit_service}' verified healthy "
                f"(latency: {verify_status.latency_ms}ms)."
            )
            self._log(
                audit_service,
                EventType.REMEDIATION_SUCCEEDED,
                Severity.INFO,
                msg,
                details={"latency_ms": verify_status.latency_ms, "attempt": attempts_now},
            )
            return RemediationResult(
                executed=True,
                action=action,
                target_service=canonical,
                success=True,
                verified_healthy=True,
                attempts_used=attempts_now,
                verification_latency_ms=verify_status.latency_ms,
                message=msg,
            )

        msg = (
            f"Remediation '{action}' ran for '{canonical}', but post-check still failed: "
            f"{verify_status.error}"
        )
        self._log(
            audit_service,
            EventType.REMEDIATION_FAILED,
            Severity.CRITICAL,
            msg,
            details={"attempt": attempts_now, "verification_error": verify_status.error},
        )
        return RemediationResult(
            executed=True,
            action=action,
            target_service=canonical,
            success=False,
            verified_healthy=False,
            attempts_used=attempts_now,
            message=msg,
        )
