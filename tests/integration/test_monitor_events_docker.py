"""Integration tests for MonitoringEngine with DockerMonitor and EventLogger."""
import json
import subprocess
from unittest import mock
from monitor.config import MonitorConfig
from monitor.docker_monitor import DockerMonitor
from monitor.engine import MonitoringEngine
from monitor.events import EventLogger
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.resources import ResourceStatus, SystemResourceMonitor
from monitor.summary import format_summary


def test_engine_and_summary_handle_windows_docker_daemon_error(tmp_path):
    """Verify Windows Docker Desktop pipe errors map to [UNAVAILABLE] and log cleanly."""
    log_file = tmp_path / "monitor.log"
    config = MonitorConfig(
        log_file=str(log_file),
        incident_history_file="",
        containers=["autosre-web"],
    )

    running_payload = json.dumps([
        {
            "Id": "abc1234567890",
            "State": {"Status": "running", "Running": True, "ExitCode": 0},
            "RestartCount": 0,
        }
    ])
    win_pipe_err = (
        'error during connect: Get "http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/'
        'v1.51/containers/autosre-web/json": open //./pipe/dockerDesktopLinuxEngine: '
        "The system cannot find the file specified."
    )

    responses = iter([
        subprocess.CompletedProcess(args=["docker"], returncode=0, stdout=running_payload, stderr=""),
        subprocess.CompletedProcess(args=["docker"], returncode=1, stdout="", stderr=win_pipe_err),
    ])

    docker_monitor = DockerMonitor(
        config=config,
        command_runner=lambda *args, **kwargs: next(responses),
    )
    health_checker = mock.MagicMock(spec=ServiceHealthChecker)
    health_checker.check_all.return_value = {
        "flask_app": ServiceStatus(name="flask_app", healthy=True, status="healthy", latency_ms=5.0)
    }
    resource_monitor = mock.MagicMock(spec=SystemResourceMonitor)
    resource_monitor.check_resources.return_value = ResourceStatus(
        cpu_percent=20.0,
        cpu_warning=False,
        memory_percent=40.0,
        memory_warning=False,
        memory_used_gb=6.0,
        memory_total_gb=16.0,
        disk_percent=50.0,
        disk_warning=False,
        disk_used_gb=100.0,
        disk_total_gb=200.0,
    )
    event_logger = EventLogger(log_file=str(log_file))
    engine = MonitoringEngine(
        config=config,
        health_checker=health_checker,
        docker_monitor=docker_monitor,
        resource_monitor=resource_monitor,
        event_logger=event_logger,
    )

    with mock.patch.object(docker_monitor, "is_docker_installed", return_value=True):
        report1 = engine.run_once()
        assert report1.containers["autosre-web"].status == "running"
        assert event_logger.get_recent_events(limit=0) == []

        report2 = engine.run_once()
        assert report2.containers["autosre-web"].status == "docker_unavailable"
        assert report2.containers["autosre-web"].state == "daemon_unreachable"
        summary = format_summary(report2)
        assert "[UNAVAILABLE]" in summary
        assert "[NOT FOUND]" not in summary
        assert event_logger.total_failure_events == 1
