"""Unit tests for MonitoringEngine state transitions and deduplication."""
import tempfile
from unittest import mock
import pytest
from monitor.config import MonitorConfig
from monitor.docker_monitor import ContainerStatus, DockerMonitor
from monitor.engine import MonitoringEngine
from monitor.events import EventLogger, EventType, Severity
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.resources import ResourceStatus, SystemResourceMonitor


@pytest.fixture
def test_engine():
    """Fixture providing an isolated MonitoringEngine with temp log file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = f"{tmpdir}/engine_test.log"
        config = MonitorConfig(log_file=log_file)
        logger = EventLogger(log_file=log_file)
        health_checker = mock.MagicMock(spec=ServiceHealthChecker)
        docker_monitor = mock.MagicMock(spec=DockerMonitor)
        resource_monitor = mock.MagicMock(spec=SystemResourceMonitor)

        engine = MonitoringEngine(
            config=config,
            health_checker=health_checker,
            docker_monitor=docker_monitor,
            resource_monitor=resource_monitor,
            event_logger=logger,
        )
        yield engine


def test_service_failure_and_recovery_deduplication(test_engine):
    """Verify state transitions trigger failure and recovery events without repeat spam."""
    engine = test_engine

    healthy_svc = {
        "postgresql": ServiceStatus(name="postgresql", healthy=True, status="healthy", latency_ms=1.5)
    }
    unhealthy_svc = {
        "postgresql": ServiceStatus(name="postgresql", healthy=False, status="unhealthy", error="Connection refused")
    }

    # Cycle 1: Initially healthy
    engine._process_service_transitions(healthy_svc)
    assert len(engine.event_logger.events) == 0
    assert engine.event_logger.total_failure_events == 0

    # Cycle 2: Failure occurs (Healthy -> Unhealthy)
    engine._process_service_transitions(unhealthy_svc)
    assert len(engine.event_logger.events) == 1
    assert engine.event_logger.total_failure_events == 1
    assert engine.event_logger.events[-1].event_type == EventType.SERVICE_DOWN
    assert engine.event_logger.events[-1].severity == Severity.CRITICAL

    # Cycle 3: Failure persists (Unhealthy -> Unhealthy) -> No duplicate log!
    engine._process_service_transitions(unhealthy_svc)
    assert len(engine.event_logger.events) == 1  # Still 1!
    assert engine.event_logger.total_failure_events == 1

    # Cycle 4: Recovery occurs (Unhealthy -> Healthy)
    engine._process_service_transitions(healthy_svc)
    assert len(engine.event_logger.events) == 2
    assert engine.event_logger.events[-1].event_type == EventType.SERVICE_RECOVERED
    assert engine.event_logger.events[-1].severity == Severity.INFO
    assert engine.event_logger.total_failure_events == 1  # Unchanged


def test_container_transitions_and_restarts(test_engine):
    """Verify container stop, recovery, and restart events."""
    engine = test_engine

    running_c = {"autosre-web": ContainerStatus(name="autosre-web", running=True, status="running", restart_count=0)}
    stopped_c = {"autosre-web": ContainerStatus(name="autosre-web", running=False, status="exited", exit_code=1, restart_count=0)}
    restarted_c = {"autosre-web": ContainerStatus(name="autosre-web", running=True, status="running", restart_count=1)}

    # Cycle 1: Initially running
    engine._process_container_transitions(running_c)
    assert len(engine.event_logger.events) == 0

    # Cycle 2: Container stops
    engine._process_container_transitions(stopped_c)
    assert len(engine.event_logger.events) == 1
    assert engine.event_logger.events[-1].event_type == EventType.CONTAINER_STOPPED
    assert engine.event_logger.total_failure_events == 1

    # Cycle 3: Still stopped (no duplicate)
    engine._process_container_transitions(stopped_c)
    assert len(engine.event_logger.events) == 1

    # Cycle 4: Container recovered with increased restart count
    engine._process_container_transitions(restarted_c)
    # Both recovered and restart events logged
    ev_types = [e.event_type for e in engine.event_logger.events]
    assert EventType.CONTAINER_RECOVERED in ev_types
    assert EventType.CONTAINER_RESTARTED in ev_types


def test_resource_warning_and_recovery(test_engine):
    """Verify resource threshold warning and recovery events."""
    engine = test_engine

    nominal = ResourceStatus(
        cpu_percent=50.0, cpu_warning=False,
        memory_percent=60.0, memory_warning=False,
        memory_used_gb=8.0, memory_total_gb=16.0,
        disk_percent=70.0, disk_warning=False,
        disk_used_gb=100.0, disk_total_gb=500.0,
    )
    high_cpu = ResourceStatus(
        cpu_percent=85.0, cpu_warning=True,
        memory_percent=60.0, memory_warning=False,
        memory_used_gb=8.0, memory_total_gb=16.0,
        disk_percent=70.0, disk_warning=False,
        disk_used_gb=100.0, disk_total_gb=500.0,
    )

    # Cycle 1: Nominal
    engine._process_resource_transitions(nominal)
    assert len(engine.event_logger.events) == 0

    # Cycle 2: CPU spike
    engine._process_resource_transitions(high_cpu)
    assert len(engine.event_logger.events) == 1
    assert engine.event_logger.events[-1].event_type == EventType.RESOURCE_WARNING
    assert engine.event_logger.total_failure_events == 1

    # Cycle 3: CPU still high (no duplicate)
    engine._process_resource_transitions(high_cpu)
    assert len(engine.event_logger.events) == 1

    # Cycle 4: CPU back to nominal
    engine._process_resource_transitions(nominal)
    assert len(engine.event_logger.events) == 2
    assert engine.event_logger.events[-1].event_type == EventType.RESOURCE_NORMAL


def test_run_once_produces_valid_report(test_engine):
    """Verify run_once gathers all metrics and returns a report."""
    engine = test_engine
    engine.health_checker.check_all.return_value = {
        "flask_app": ServiceStatus(name="flask_app", healthy=True, status="healthy", latency_ms=10.0),
        "postgresql": ServiceStatus(name="postgresql", healthy=True, status="healthy", latency_ms=2.0),
    }
    engine.docker_monitor.check_all.return_value = {
        "autosre-web": ContainerStatus(name="autosre-web", running=True, status="running")
    }
    engine.resource_monitor.check_resources.return_value = ResourceStatus(
        cpu_percent=25.0, cpu_warning=False,
        memory_percent=40.0, memory_warning=False,
        memory_used_gb=6.0, memory_total_gb=16.0,
        disk_percent=50.0, disk_warning=False,
        disk_used_gb=100.0, disk_total_gb=200.0,
    )

    report = engine.run_once()
    assert report.iteration == 1
    assert report.healthy_services_count == 2
    assert report.unhealthy_services_count == 0
    assert report.total_failure_events == 0


def test_run_loop_terminates_at_max_iterations(test_engine):
    """Verify run_loop respects max_iterations."""
    engine = test_engine
    with mock.patch.object(engine, "run_once", wraps=engine.run_once) as mock_once, \
         mock.patch("time.sleep"):
        engine.health_checker.check_all.return_value = {}
        engine.docker_monitor.check_all.return_value = {}
        engine.resource_monitor.check_resources.return_value = ResourceStatus(
            cpu_percent=10.0, cpu_warning=False,
            memory_percent=10.0, memory_warning=False,
            memory_used_gb=1.0, memory_total_gb=16.0,
            disk_percent=10.0, disk_warning=False,
            disk_used_gb=1.0, disk_total_gb=100.0,
        )

        engine.run_loop(interval=0.01, max_iterations=3, print_summary=False)
        assert mock_once.call_count == 3
