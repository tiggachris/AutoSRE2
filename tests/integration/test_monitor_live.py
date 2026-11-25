"""Integration tests for the AutoSRE Health Monitoring Subsystem."""
import os
import tempfile
import threading
import time
import pytest
from app import create_app
from app.config import Config
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.events import EventType, Severity
from monitor.health import ServiceHealthChecker
from monitor.resources import SystemResourceMonitor


class LiveTestConfig(Config):
    TESTING = True
    DEBUG = False


@pytest.fixture(scope="module")
def live_flask_server():
    """Start a real Flask HTTP server in a background thread for live probing."""
    import werkzeug.serving
    app = create_app(LiveTestConfig())

    server = werkzeug.serving.make_server("127.0.0.1", 5055, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.5)

    yield "http://127.0.0.1:5055/health"

    server.shutdown()
    thread.join(timeout=2)


def is_live_db_running():
    """Check if PostgreSQL on port 5434 is reachable."""
    checker = ServiceHealthChecker()
    res = checker.check_postgres()
    return res.healthy


def test_system_resource_monitor_real_metrics():
    """Verify SystemResourceMonitor collects real psutil metrics."""
    monitor = SystemResourceMonitor()
    res = monitor.check_resources()

    assert 0.0 <= res.cpu_percent <= 100.0
    assert 0.0 <= res.memory_percent <= 100.0
    assert 0.0 <= res.disk_percent <= 100.0
    assert res.memory_total_gb > 0.0
    assert res.disk_total_gb > 0.0


def test_live_flask_health_check(live_flask_server):
    """Verify live HTTP health probe against running Flask app."""
    config = MonitorConfig(flask_url=live_flask_server)
    checker = ServiceHealthChecker(config)

    res = checker.check_flask_app()
    assert res.healthy is True
    assert res.status == "healthy"
    assert res.latency_ms is not None
    assert res.latency_ms > 0
    assert res.details.get("status_code") == 200


@pytest.mark.skipif(not is_live_db_running(), reason="Live PostgreSQL database not reachable on port 5434")
def test_live_postgres_health_check():
    """Verify live database connectivity probe against running PostgreSQL instance."""
    checker = ServiceHealthChecker()
    res = checker.check_postgres()
    assert res.healthy is True
    assert res.status == "healthy"
    assert res.latency_ms is not None
    assert res.latency_ms > 0
    assert res.details.get("database") == "autosre_db"


def test_live_failure_and_recovery_cycle(live_flask_server):
    """End-to-end failure detection and recovery verification with actual event logging."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = os.path.join(tmpdir, "live_monitor.log")
        config = MonitorConfig(
            log_file=log_file,
            flask_url=live_flask_server,
            cpu_threshold=99.0,
            memory_threshold=99.0,
            disk_threshold=99.0,
        )

        engine = MonitoringEngine(config=config)

        # 1. Initial cycle: Flask is healthy
        report1 = engine.run_once()
        assert report1.services["flask_app"].healthy is True
        assert engine.event_logger.total_failure_events == 0

        # 2. Simulate failure: Point Flask URL to an inactive port
        engine.config.flask_url = "http://127.0.0.1:59998/health"
        report2 = engine.run_once()
        assert report2.services["flask_app"].healthy is False
        assert engine.event_logger.total_failure_events == 1

        # Check event log file was written with CRITICAL SERVICE_DOWN
        with open(log_file, "r", encoding="utf-8") as f:
            log_content = f.read()
        assert "[CRITICAL] [SERVICE_DOWN] [flask_app]" in log_content

        # 3. Simulate persistence: failure continues without spamming log
        report3 = engine.run_once()
        assert report3.services["flask_app"].healthy is False
        assert engine.event_logger.total_failure_events == 1  # Not incremented again

        # 4. Simulate recovery: Point Flask URL back to healthy live server
        engine.config.flask_url = live_flask_server
        report4 = engine.run_once()
        assert report4.services["flask_app"].healthy is True
        assert engine.event_logger.total_failure_events == 1  # Stays at 1

        # Check event log file has INFO SERVICE_RECOVERED
        with open(log_file, "r", encoding="utf-8") as f:
            updated_log = f.read()
        assert "[INFO] [SERVICE_RECOVERED] [flask_app]" in updated_log
