"""Live demonstration and verification of AutoSRE Health Monitoring Subsystem v0.2.

Demonstrates:
1. Initial healthy state for Flask and PostgreSQL.
2. Failure alert when PostgreSQL becomes unreachable.
3. Recovery event when PostgreSQL returns to service.
4. Failure detection when Flask application stops responding.
5. Resource metrics collection (CPU, RAM, Disk).
6. Dedicated event log file inspection.
"""
import os
import subprocess
import sys
import threading
import time
import werkzeug.serving
from app import create_app
from app.config import Config
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.events import EventType, Severity
from monitor.summary import format_summary


def print_step(num: int, title: str):
    print("\n" + "=" * 80)
    print(f" STEP {num}: {title}")
    print("=" * 80)


def main():
    log_file = "logs/demo_monitor.log"
    if os.path.exists(log_file):
        os.remove(log_file)

    print("Starting AutoSRE Monitoring Subsystem Demonstration...")

    # Start a live Flask server on port 5001 for the demo
    class DemoConfig(Config):
        TESTING = True
        DEBUG = False
        PORT = 5001

    flask_app = create_app(DemoConfig())
    server = werkzeug.serving.make_server("127.0.0.1", 5001, flask_app)
    flask_thread = threading.Thread(target=server.serve_forever, daemon=True)
    flask_thread.start()
    time.sleep(0.5)

    # Initialize MonitorConfig
    config = MonitorConfig(
        log_file=log_file,
        flask_url="http://127.0.0.1:5001/health",
        db_port=5434,
        check_interval=10.0,
        cpu_threshold=80.0,
        memory_threshold=85.0,
        disk_threshold=90.0,
    )
    engine = MonitoringEngine(config=config)

    # -------------------------------------------------------------------------
    # 1. Initial healthy state
    # -------------------------------------------------------------------------
    print_step(1, "Verify Flask and PostgreSQL Initially Report Healthy")
    report1 = engine.run_once()
    print(format_summary(report1))

    flask_ok = report1.services["flask_app"].healthy
    pg_ok = report1.services["postgresql"].healthy
    print(f"\n>> Check Result: Flask Healthy = {flask_ok}, PostgreSQL Healthy = {pg_ok}")
    assert flask_ok, "Flask app should be healthy"
    assert pg_ok, "PostgreSQL should be healthy"

    # -------------------------------------------------------------------------
    # 2. Stopping PostgreSQL triggers a failure alert
    # -------------------------------------------------------------------------
    print_step(2, "Simulate PostgreSQL Outage -> Failure Alert Triggered")
    # Point database port to inactive port 59997
    engine.config.db_port = 59997
    report2 = engine.run_once()
    print(format_summary(report2))

    assert not report2.services["postgresql"].healthy, "PostgreSQL should report unhealthy"
    assert any(
        e.service == "postgresql" and e.event_type == EventType.SERVICE_DOWN
        for e in engine.event_logger.events
    ), "SERVICE_DOWN event must be logged"
    print("\n>> Failure Alert Successfully Recorded in Event Log!")

    # -------------------------------------------------------------------------
    # 3. Restarting PostgreSQL triggers a recovery event
    # -------------------------------------------------------------------------
    print_step(3, "Simulate PostgreSQL Recovery -> Recovery Event Triggered")
    # Restore database port to 5434
    engine.config.db_port = 5434
    report3 = engine.run_once()
    print(format_summary(report3))

    assert report3.services["postgresql"].healthy, "PostgreSQL should report healthy again"
    assert any(
        e.service == "postgresql" and e.event_type == EventType.SERVICE_RECOVERED
        for e in engine.event_logger.events
    ), "SERVICE_RECOVERED event must be logged"
    print("\n>> Recovery Event Successfully Recorded in Event Log!")

    # -------------------------------------------------------------------------
    # 4. Stopping Flask application is detected
    # -------------------------------------------------------------------------
    print_step(4, "Simulate Flask App Down -> Failure Alert Triggered")
    server.shutdown()
    flask_thread.join(timeout=2)
    time.sleep(0.5)

    report4 = engine.run_once()
    print(format_summary(report4))

    assert not report4.services["flask_app"].healthy, "Flask app should report unhealthy"
    assert any(
        e.service == "flask_app" and e.event_type == EventType.SERVICE_DOWN
        for e in engine.event_logger.events
    ), "Flask SERVICE_DOWN event must be logged"
    print("\n>> Flask Failure Alert Successfully Recorded in Event Log!")

    # -------------------------------------------------------------------------
    # 5. Resource metrics collected successfully
    # -------------------------------------------------------------------------
    print_step(5, "Validate System Resource Monitoring Metrics")
    res = report4.resources
    print(f">> CPU Utilisation : {res.cpu_percent:.1f}% (Warning: {res.cpu_warning})")
    print(f">> RAM Utilisation : {res.memory_percent:.1f}% [{res.memory_used_gb:.2f} GB / {res.memory_total_gb:.2f} GB] (Warning: {res.memory_warning})")
    print(f">> Disk Utilisation: {res.disk_percent:.1f}% [{res.disk_used_gb:.2f} GB / {res.disk_total_gb:.2f} GB] (Warning: {res.disk_warning})")
    assert 0.0 <= res.cpu_percent <= 100.0
    assert 0.0 <= res.memory_percent <= 100.0
    assert 0.0 <= res.disk_percent <= 100.0
    print("\n>> Resource Metrics Collected Successfully!")

    # -------------------------------------------------------------------------
    # 6. Event logs written correctly
    # -------------------------------------------------------------------------
    print_step(6, "Inspect Dedicated Monitoring Log File")
    with open(log_file, "r", encoding="utf-8") as f:
        log_content = f.read()

    print(f"Log file location: {log_file}")
    print("--- Log Content ---")
    print(log_content.strip())
    print("-------------------")

    assert "[CRITICAL] [SERVICE_DOWN] [postgresql]" in log_content
    assert "[INFO] [SERVICE_RECOVERED] [postgresql]" in log_content
    assert "[CRITICAL] [SERVICE_DOWN] [flask_app]" in log_content
    print("\n>> Event Log Verification Complete: All Events Logged with Accurate Severities!")

    print("\n" + "=" * 80)
    print(" ALL 6 VERIFICATION CHECKS PASSED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    main()
