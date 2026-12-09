"""Unit tests for the Closed-Loop AutoHealOrchestrator."""
from unittest import mock
from agents.orchestrator import AutoHealOrchestrator, format_agent_cycle
from agents.remediation import RemediationAgent
from failure_injector import FailureInjector
from monitor.config import MonitorConfig
from monitor.docker_monitor import ContainerStatus, DockerMonitor
from monitor.engine import MonitoringEngine
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.resources import ResourceStatus, SystemResourceMonitor


def test_orchestrator_closed_loop_auto_heal(tmp_path):
    log_file = str(tmp_path / "monitor.log")
    history_file = str(tmp_path / "incidents.json")
    config = MonitorConfig(log_file=log_file, incident_history_file=history_file)

    health_checker = mock.MagicMock(spec=ServiceHealthChecker)
    pg_down = ServiceStatus(name="postgresql", healthy=False, status="unhealthy", error="Connection refused")
    flask_503 = ServiceStatus(
        name="flask_app",
        healthy=False,
        status="unhealthy",
        error="App returned status 'unhealthy'",
        details={"status_code": 503, "payload": {"database": {"status": "unhealthy"}}},
    )
    pg_ok = ServiceStatus(name="postgresql", healthy=True, status="healthy", latency_ms=3.2)
    flask_ok = ServiceStatus(name="flask_app", healthy=True, status="healthy", latency_ms=5.1)

    # 1. Monitor cycle detects PG down & Flask 503; 2. Follow-up cycle confirms both healthy
    health_checker.check_all.side_effect = [
        {"flask_app": flask_503, "postgresql": pg_down},
        {"flask_app": flask_ok, "postgresql": pg_ok},
    ]
    health_checker.check_postgres.return_value = pg_ok

    docker_monitor = mock.MagicMock(spec=DockerMonitor)
    docker_monitor.check_all.return_value = {
        "ares-web": ContainerStatus(name="ares-web", running=False, status="docker_unavailable"),
        "ares-postgres": ContainerStatus(name="ares-postgres", running=False, status="docker_unavailable"),
    }

    resource_monitor = mock.MagicMock(spec=SystemResourceMonitor)
    resource_monitor.check_resources.return_value = ResourceStatus(
        cpu_percent=12.0,
        cpu_warning=False,
        memory_percent=45.0,
        memory_warning=False,
        memory_used_gb=7.0,
        memory_total_gb=16.0,
        disk_percent=30.0,
        disk_warning=False,
        disk_used_gb=75.0,
        disk_total_gb=250.0,
    )

    engine = MonitoringEngine(
        config=config,
        health_checker=health_checker,
        docker_monitor=docker_monitor,
        resource_monitor=resource_monitor,
    )

    injector = mock.MagicMock(spec=FailureInjector)
    injector.start.return_value = (True, "PostgreSQL started")

    remediation_agent = RemediationAgent(
        config=config,
        injector=injector,
        health_checker=health_checker,
        event_logger=engine.event_logger,
        verification_attempts=1,
        sleeper=lambda _: None,
    )

    orchestrator = AutoHealOrchestrator(
        config=config,
        engine=engine,
        remediation_agent=remediation_agent,
    )

    result = orchestrator.run_once()
    assert result.diagnosis.issue_type == "CASCADING_APP_FAILURE"
    assert result.diagnosis.target_service == "postgres"
    assert result.remediation is not None
    assert result.remediation.verified_healthy is True
    assert result.followup_report is not None
    assert result.followup_report.healthy_services_count == 2
    assert "RECOVERED" in format_agent_cycle(result)
