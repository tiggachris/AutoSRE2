"""Unit tests for the Rule-Based Diagnosis Agent."""
from datetime import datetime
from agents.diagnosis import DiagnosisAgent
from monitor.docker_monitor import ContainerStatus
from monitor.events import EventLogger, EventType
from monitor.health import ServiceStatus
from monitor.incident_history import IncidentHistory
from monitor.resources import ResourceStatus
from monitor.summary import MonitoringReport


def _make_report(
    *,
    pg_healthy=True,
    pg_error=None,
    flask_healthy=True,
    flask_error=None,
    flask_details=None,
    containers=None,
    cpu_warning=False,
):
    return MonitoringReport(
        timestamp=datetime(2026, 12, 9, 8, 0, 0),
        iteration=1,
        uptime_seconds=5.0,
        services={
            "postgresql": ServiceStatus(
                name="postgresql",
                healthy=pg_healthy,
                status="healthy" if pg_healthy else "unhealthy",
                error=pg_error,
            ),
            "flask_app": ServiceStatus(
                name="flask_app",
                healthy=flask_healthy,
                status="healthy" if flask_healthy else "unhealthy",
                error=flask_error,
                details=flask_details or {},
            ),
        },
        containers=containers or {},
        resources=ResourceStatus(
            cpu_percent=92.0 if cpu_warning else 15.0,
            cpu_warning=cpu_warning,
            memory_percent=50.0,
            memory_warning=False,
            memory_used_gb=8.0,
            memory_total_gb=16.0,
            disk_percent=40.0,
            disk_warning=False,
            disk_used_gb=100.0,
            disk_total_gb=250.0,
        ),
        total_failure_events=0,
    )


def test_diagnosis_healthy_baseline():
    agent = DiagnosisAgent()
    finding = agent.diagnose(_make_report())
    assert finding.issue_type == "HEALTHY"
    assert finding.requires_remediation is False
    assert finding.recommended_action == "none"


def test_diagnosis_cascading_flask_503_identifies_postgres_root_cause(tmp_path):
    """When PostgreSQL is down and Flask returns 503, root cause must be PostgreSQL, not Flask."""
    history = IncidentHistory(str(tmp_path / "incidents.json"))
    history.record_incident("postgresql", "SERVICE_DOWN", "CRITICAL", "Connection refused")
    logger = EventLogger(str(tmp_path / "monitor.log"), incident_history=history)

    agent = DiagnosisAgent(incident_history=history, event_logger=logger)
    report = _make_report(
        pg_healthy=False,
        pg_error="Database connection failed: Connection refused",
        flask_healthy=False,
        flask_error="App returned status 'unhealthy'",
        flask_details={"status_code": 503, "payload": {"database": {"status": "unhealthy"}}},
    )

    finding = agent.diagnose(report)
    assert finding.issue_type == "CASCADING_APP_FAILURE"
    assert finding.root_cause_service == "postgresql"
    assert finding.target_service == "postgres"
    assert finding.recommended_action == "start_service"
    assert finding.requires_remediation is True
    assert "postgresql" in finding.affected_services
    assert "flask_app" in finding.affected_services
    assert finding.evidence["recent_history_count"] == 1
    assert any(e.event_type == EventType.DIAGNOSIS_COMPLETED for e in logger.events)

    # Repeating the identical diagnosis does not spam duplicate DIAGNOSIS_COMPLETED logs
    before_count = len(logger.events)
    agent.diagnose(report)
    assert len(logger.events) == before_count


def test_diagnosis_flask_only_outage():
    agent = DiagnosisAgent()
    report = _make_report(
        pg_healthy=True,
        flask_healthy=False,
        flask_error="Request timed out after 3.0s",
        containers={"ares-web": ContainerStatus(name="ares-web", running=True, status="running")},
    )
    finding = agent.diagnose(report)
    assert finding.issue_type == "APP_OUTAGE"
    assert finding.root_cause_service == "flask_app"
    assert finding.target_service == "flask"
    assert finding.recommended_action == "restart_service"
    assert finding.requires_remediation is True


def test_diagnosis_resource_pressure_requires_manual_inspection():
    agent = DiagnosisAgent()
    finding = agent.diagnose(_make_report(cpu_warning=True))
    assert finding.issue_type == "RESOURCE_PRESSURE"
    assert finding.recommended_action == "manual_inspection"
    assert finding.requires_remediation is False
