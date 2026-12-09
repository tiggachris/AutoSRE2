"""Unit tests for the Safe Playbook-Based Remediation Agent."""
from unittest import mock
from agents.diagnosis import DiagnosisFinding
from agents.remediation import RemediationAgent
from failure_injector import FailureInjector
from monitor.events import EventLogger, EventType, Severity
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.incident_history import IncidentHistory


def _pg_finding(action="start_service", target="postgres"):
    return DiagnosisFinding(
        issue_type="DATABASE_OUTAGE",
        severity="CRITICAL",
        summary="PostgreSQL unreachable",
        root_cause_service="postgresql",
        target_service=target,
        recommended_action=action,
        affected_services=["postgresql"],
    )


def test_remediation_executes_and_verifies_recovery(tmp_path):
    history = IncidentHistory(str(tmp_path / "incidents.json"))
    logger = EventLogger(str(tmp_path / "monitor.log"), incident_history=history)
    injector = mock.MagicMock(spec=FailureInjector)
    injector.start.return_value = (True, "PostgreSQL started")

    checker = mock.MagicMock(spec=ServiceHealthChecker)
    # First verification poll still starting up, second succeeds
    checker.check_postgres.side_effect = [
        ServiceStatus(name="postgresql", healthy=False, status="unhealthy", error="starting up"),
        ServiceStatus(name="postgresql", healthy=True, status="healthy", latency_ms=12.5),
    ]

    agent = RemediationAgent(
        injector=injector,
        health_checker=checker,
        event_logger=logger,
        verification_attempts=3,
        verification_delay=0.0,
        sleeper=lambda _: None,
    )

    result = agent.remediate(_pg_finding())
    assert result.executed is True
    assert result.success is True
    assert result.verified_healthy is True
    assert result.verification_latency_ms == 12.5
    injector.start.assert_called_once_with("postgres")

    event_types = [e.event_type for e in logger.events]
    assert EventType.REMEDIATION_ATTEMPTED in event_types
    assert EventType.REMEDIATION_SUCCEEDED in event_types
    assert len(history.get_records()) == 2


def test_remediation_blocks_unauthorized_target_and_action(tmp_path):
    logger = EventLogger(str(tmp_path / "monitor.log"))
    injector = mock.MagicMock(spec=FailureInjector)
    agent = RemediationAgent(injector=injector, event_logger=logger)

    bad_target = agent.remediate(_pg_finding(target="redis"))
    assert bad_target.executed is False
    assert bad_target.skipped_reason == "safeguard_violation"

    # Bypass requires_remediation only if action is in allowlist; test direct unauthorized action handling
    bad_action_finding = _pg_finding(action="delete_database", target="postgres")
    bad_action = agent.remediate(bad_action_finding)
    assert bad_action.executed is False
    assert bad_action.skipped_reason == "no_automated_action_required"
    injector.start.assert_not_called()


def test_remediation_dry_run_does_not_mutate_services(tmp_path):
    logger = EventLogger(str(tmp_path / "monitor.log"))
    injector = mock.MagicMock(spec=FailureInjector)
    agent = RemediationAgent(injector=injector, event_logger=logger, dry_run=True)

    result = agent.remediate(_pg_finding())
    assert result.executed is False
    assert result.dry_run is True
    assert result.skipped_reason == "dry_run"
    injector.start.assert_not_called()


def test_remediation_cooldown_and_max_retries_escalation(tmp_path):
    logger = EventLogger(str(tmp_path / "monitor.log"))
    injector = mock.MagicMock(spec=FailureInjector)
    injector.restart.return_value = (True, "Restarted")

    checker = mock.MagicMock(spec=ServiceHealthChecker)
    checker.check_postgres.return_value = ServiceStatus(
        name="postgresql", healthy=False, status="unhealthy", error="Still down"
    )

    now = [100.0]
    agent = RemediationAgent(
        injector=injector,
        health_checker=checker,
        event_logger=logger,
        max_retries=2,
        cooldown_seconds=10.0,
        verification_attempts=1,
        clock=lambda: now[0],
        sleeper=lambda _: None,
    )

    finding = _pg_finding(action="restart_service")

    # Attempt 1 fails post-verification
    r1 = agent.remediate(finding)
    assert r1.executed is True
    assert r1.verified_healthy is False
    assert r1.attempts_used == 1

    # Attempt within cooldown -> skipped
    now[0] = 105.0
    r_cool = agent.remediate(finding)
    assert r_cool.executed is False
    assert r_cool.skipped_reason == "cooldown_active"

    # Attempt 2 after cooldown fails post-verification
    now[0] = 115.0
    r2 = agent.remediate(finding)
    assert r2.executed is True
    assert r2.attempts_used == 2

    # Attempt 3 exceeds max_retries -> escalated
    now[0] = 130.0
    r3 = agent.remediate(finding)
    assert r3.executed is False
    assert r3.escalated is True
    assert r3.skipped_reason == "max_retries_exceeded"
    assert logger.events[-1].severity == Severity.CRITICAL
