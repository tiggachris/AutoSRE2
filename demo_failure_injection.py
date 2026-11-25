"""End-to-End Failure Injection and Health Monitoring Integration Test.

Demonstrates:
1. Initial baseline: Both PostgreSQL and Flask are healthy.
2. Failure injection: Stop PostgreSQL using failure_injector.py.
3. Health Monitor detection: Verifies failure alert (CRITICAL SERVICE_DOWN).
4. Failure recovery: Restart PostgreSQL using failure_injector.py.
5. Health Monitor recovery: Verifies recovery event (INFO SERVICE_RECOVERED).
6. Failure injection: Stop Flask using failure_injector.py.
7. Health Monitor detection: Verifies Flask failure alert.
8. Failure recovery: Restart Flask using failure_injector.py.
9. Health Monitor recovery: Verifies Flask recovery event.
10. Safeguard validation: Verifies unauthorized targets are rejected.
11. Event log inspection.
"""
import os
import sys
import time
from failure_injector import FailureInjector, validate_target, SafeguardViolationError
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.events import EventType, Severity
from monitor.summary import format_summary


def print_banner(step_num: int, title: str):
    print("\n" + "=" * 80)
    print(f" STEP {step_num}: {title}")
    print("=" * 80)


def main():
    log_file = "logs/failure_injection_demo.log"
    if os.path.exists(log_file):
        os.remove(log_file)

    print("================================================================================")
    print("     AutoSRE Failure Injection Module - Integration Verification               ")
    print("================================================================================")

    injector = FailureInjector(mode="auto")

    # Start live services
    print("[INIT] Starting PostgreSQL and Flask services...")
    injector.start("postgres")
    injector.start("flask")
    time.sleep(2)

    monitor_config = MonitorConfig(
        log_file=log_file,
        flask_url="http://127.0.0.1:5000/health",
        db_port=5434,
        check_interval=10.0,
        cpu_threshold=99.0,
        memory_threshold=99.0,
        disk_threshold=99.0,
    )
    engine = MonitoringEngine(config=monitor_config)

    # -------------------------------------------------------------------------
    # STEP 1: Verify Initial Baseline
    # -------------------------------------------------------------------------
    print_banner(1, "Verify Initial Baseline (Both Services Running and Healthy)")
    report1 = engine.run_once()
    print(format_summary(report1))

    assert report1.services["flask_app"].healthy is True, "Flask should be healthy"
    assert report1.services["postgresql"].healthy is True, "PostgreSQL should be healthy"
    print("\n>> Baseline Confirmed: Both Flask and PostgreSQL are HEALTHY!")

    # -------------------------------------------------------------------------
    # STEP 2: Stop PostgreSQL via Failure Injector
    # -------------------------------------------------------------------------
    print_banner(2, "Inject Failure: Stop PostgreSQL via failure_injector.py")
    ok, msg = injector.stop("postgres")
    assert ok, f"PostgreSQL stop failed: {msg}"
    time.sleep(1)

    # -------------------------------------------------------------------------
    # STEP 3: Verify Health Monitor Detects PostgreSQL Failure
    # -------------------------------------------------------------------------
    print_banner(3, "Health Monitor Detection: Verify PostgreSQL Outage Detected")
    report2 = engine.run_once()
    print(format_summary(report2))

    assert report2.services["postgresql"].healthy is False, "PostgreSQL should be unhealthy"
    assert any(
        e.service == "postgresql" and e.event_type == EventType.SERVICE_DOWN and e.severity == Severity.CRITICAL
        for e in engine.event_logger.events
    ), "CRITICAL SERVICE_DOWN event must be logged"
    print("\n>> Failure Alert Verified: Health Monitor detected PostgreSQL crash and logged CRITICAL alert!")

    # -------------------------------------------------------------------------
    # STEP 4: Restart PostgreSQL via Failure Injector
    # -------------------------------------------------------------------------
    print_banner(4, "Recover Service: Restart PostgreSQL via failure_injector.py")
    ok, msg = injector.start("postgres")
    assert ok, f"PostgreSQL start failed: {msg}"
    time.sleep(2)

    # -------------------------------------------------------------------------
    # STEP 5: Verify Health Monitor Detects PostgreSQL Recovery
    # -------------------------------------------------------------------------
    print_banner(5, "Health Monitor Verification: Verify PostgreSQL Recovery Detected")
    report3 = engine.run_once()
    print(format_summary(report3))

    assert report3.services["postgresql"].healthy is True, "PostgreSQL should be healthy again"
    assert any(
        e.service == "postgresql" and e.event_type == EventType.SERVICE_RECOVERED and e.severity == Severity.INFO
        for e in engine.event_logger.events
    ), "INFO SERVICE_RECOVERED event must be logged"
    print("\n>> Recovery Verified: Health Monitor detected PostgreSQL recovery and logged INFO event!")

    # -------------------------------------------------------------------------
    # STEP 6: Stop Flask App via Failure Injector
    # -------------------------------------------------------------------------
    print_banner(6, "Inject Failure: Stop Flask Web App via failure_injector.py")
    ok, msg = injector.stop("flask")
    assert ok, f"Flask stop failed: {msg}"
    time.sleep(1)

    # -------------------------------------------------------------------------
    # STEP 7: Verify Health Monitor Detects Flask Outage
    # -------------------------------------------------------------------------
    print_banner(7, "Health Monitor Detection: Verify Flask Outage Detected")
    report4 = engine.run_once()
    print(format_summary(report4))

    assert report4.services["flask_app"].healthy is False, "Flask should be unhealthy"
    assert any(
        e.service == "flask_app" and e.event_type == EventType.SERVICE_DOWN and e.severity == Severity.CRITICAL
        for e in engine.event_logger.events
    ), "CRITICAL SERVICE_DOWN event must be logged for Flask"
    print("\n>> Failure Alert Verified: Health Monitor detected Flask outage and logged CRITICAL alert!")

    # -------------------------------------------------------------------------
    # STEP 8: Restart Flask App via Failure Injector
    # -------------------------------------------------------------------------
    print_banner(8, "Recover Service: Restart Flask Web App via failure_injector.py")
    ok, msg = injector.start("flask")
    assert ok, f"Flask start failed: {msg}"
    time.sleep(2)

    # -------------------------------------------------------------------------
    # STEP 9: Verify Health Monitor Detects Flask Recovery
    # -------------------------------------------------------------------------
    print_banner(9, "Health Monitor Verification: Verify Flask Recovery Detected")
    report5 = engine.run_once()
    print(format_summary(report5))

    assert report5.services["flask_app"].healthy is True, "Flask should be healthy again"
    assert any(
        e.service == "flask_app" and e.event_type == EventType.SERVICE_RECOVERED and e.severity == Severity.INFO
        for e in engine.event_logger.events
    ), "INFO SERVICE_RECOVERED event must be logged for Flask"
    print("\n>> Recovery Verified: Health Monitor detected Flask recovery and logged INFO event!")

    # -------------------------------------------------------------------------
    # STEP 10: Test Safeguards Against Unauthorized Targets
    # -------------------------------------------------------------------------
    print_banner(10, "Validate Safeguards: Ensure Unrelated Containers Cannot Be Stopped")
    unauthorized_targets = ["redis", "nginx", "production-db", "billing-service"]
    for ut in unauthorized_targets:
        try:
            injector.stop(ut)
            assert False, f"Safeguard failed: '{ut}' was not blocked!"
        except SafeguardViolationError as e:
            print(f">> Safeguard successfully blocked target '{ut}':\n   {e.args[0].splitlines()[0]}")

    # -------------------------------------------------------------------------
    # STEP 11: Inspect Dedicated Event Log File
    # -------------------------------------------------------------------------
    print_banner(11, "Inspect Dedicated Event Log File")
    with open(log_file, "r", encoding="utf-8") as f:
        log_content = f.read()

    print(f"Log file: {log_file}")
    print("--- Log Content ---")
    print(log_content.strip())
    print("-------------------")

    assert "[CRITICAL] [SERVICE_DOWN] [postgresql]" in log_content
    assert "[INFO] [SERVICE_RECOVERED] [postgresql]" in log_content
    assert "[CRITICAL] [SERVICE_DOWN] [flask_app]" in log_content
    assert "[INFO] [SERVICE_RECOVERED] [flask_app]" in log_content

    print("\n" + "=" * 80)
    print(" ALL 11 FAILURE INJECTION AND HEALTH MONITOR CHECKS PASSED!")
    print("=" * 80)


if __name__ == "__main__":
    main()
