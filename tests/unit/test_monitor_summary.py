"""Unit tests for summary formatting."""
from datetime import datetime
from monitor.docker_monitor import ContainerStatus
from monitor.events import EventType, MonitoringEvent, Severity
from monitor.health import ServiceStatus
from monitor.resources import ResourceStatus
from monitor.summary import MonitoringReport, format_summary


def test_format_summary_output():
    """Verify format_summary includes all required metrics and sections."""
    services = {
        "flask_app": ServiceStatus(name="flask_app", healthy=True, status="healthy", latency_ms=12.4),
        "postgresql": ServiceStatus(name="postgresql", healthy=False, status="unhealthy", error="Connection refused"),
    }
    containers = {
        "autosre-web": ContainerStatus(name="autosre-web", running=True, status="running"),
        "autosre-postgres": ContainerStatus(name="autosre-postgres", running=False, status="exited", exit_code=1),
    }
    resources = ResourceStatus(
        cpu_percent=45.2,
        cpu_warning=False,
        memory_percent=78.1,
        memory_warning=False,
        memory_used_gb=12.5,
        memory_total_gb=16.0,
        disk_percent=85.0,
        disk_warning=False,
        disk_used_gb=340.0,
        disk_total_gb=400.0,
    )
    event = MonitoringEvent(
        timestamp=datetime.now(),
        service="postgresql",
        event_type=EventType.SERVICE_DOWN,
        severity=Severity.CRITICAL,
        description="Connection refused",
    )

    report = MonitoringReport(
        timestamp=datetime(2026, 11, 25, 8, 30, 0),
        iteration=5,
        uptime_seconds=50.0,
        services=services,
        containers=containers,
        resources=resources,
        total_failure_events=1,
        recent_events=[event],
    )

    assert report.healthy_services_count == 1
    assert report.unhealthy_services_count == 1

    summary = format_summary(report)
    assert "AutoSRE Health Monitoring Subsystem" in summary
    assert "Cycle: #5" in summary
    assert "1 Healthy | 1 Unhealthy" in summary
    assert "flask_app" in summary
    assert "[HEALTHY]" in summary
    assert "postgresql" in summary
    assert "[UNHEALTHY]" in summary
    assert "autosre-web" in summary
    assert "[RUNNING]" in summary
    assert "autosre-postgres" in summary
    assert "[EXITED]" in summary
    assert "CPU Utilisation" in summary
    assert "45.2%" in summary
    assert "Total Failure Events Detected : 1" in summary
    assert "Recent Logged Events" in summary
