"""Live Closed-Loop Auto-Healing Demonstration (Monitor -> Diagnose -> Remediate -> Verify).

Demonstrates:
1. Initial healthy baseline for PostgreSQL and Flask (in-process test server).
2. Crash injection: stops PostgreSQL using FailureInjector.
3. Monitoring detection + DiagnosisAgent triage (CASCADING_APP_FAILURE -> root cause: postgres).
4. Safe RemediationAgent automatic recovery + post-remediation health verification.
5. Audit trail inspection in logs/demo_auto_heal.log and logs/demo_auto_heal_incidents.json.
"""
import json
import os
import threading
import time
import werkzeug.serving
from agents.orchestrator import AutoHealOrchestrator, format_agent_cycle
from app import create_app
from app.config import Config
from failure_injector import FailureInjector
from monitor.config import MonitorConfig
from monitor.summary import format_summary


def print_banner(step_num: int, title: str):
    print("\n" + "=" * 80)
    print(f" STEP {step_num}: {title}")
    print("=" * 80)


def main():
    log_file = "logs/demo_auto_heal.log"
    history_file = "logs/demo_auto_heal_incidents.json"
    for path in (log_file, history_file):
        if os.path.exists(path):
            os.remove(path)

    injector = FailureInjector(mode="auto")

    # Ensure PostgreSQL starts healthy
    injector.start("postgres")
    time.sleep(3)

    # Start an isolated Flask app on port 5002 for safe local testing (no taskkill needed)
    class DemoConfig(Config):
        TESTING = True
        DEBUG = False
        PORT = 5002

    flask_app = create_app(DemoConfig())
    server = werkzeug.serving.make_server("127.0.0.1", 5002, flask_app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.5)

    try:
        config = MonitorConfig(
            log_file=log_file,
            incident_history_file=history_file,
            flask_url="http://127.0.0.1:5002/health",
            db_port=5434,
            cpu_threshold=99.0,
            memory_threshold=99.0,
            disk_threshold=99.0,
        )
        orchestrator = AutoHealOrchestrator(config=config)

        # Step 1: Healthy Baseline
        print_banner(1, "Baseline Check (PostgreSQL + Flask Healthy)")
        r1 = orchestrator.run_once()
        print(format_summary(r1.report))
        print(format_agent_cycle(r1))
        assert r1.report.services["postgresql"].healthy is True
        assert r1.report.services["flask_app"].healthy is True
        assert r1.diagnosis.issue_type == "HEALTHY"

        # Step 2: Inject PostgreSQL Failure
        print_banner(2, "Inject Crash: Stop PostgreSQL via FailureInjector")
        ok, _ = injector.stop("postgres")
        assert ok, "Failed to stop PostgreSQL"
        time.sleep(1)

        # Step 3: Monitor -> Diagnose -> Remediate -> Verify
        print_banner(3, "Closed-Loop Auto-Heal: Detect, Diagnose, Recover & Verify")
        r2 = orchestrator.run_once()
        print(format_summary(r2.followup_report or r2.report))
        print(format_agent_cycle(r2))

        assert r2.diagnosis.root_cause_service == "postgresql"
        assert r2.diagnosis.target_service == "postgres"
        assert r2.remediation is not None and r2.remediation.verified_healthy is True
        assert r2.followup_report is not None
        assert r2.followup_report.services["postgresql"].healthy is True
        assert r2.followup_report.services["flask_app"].healthy is True

        # Step 4: Inspect Structured Incident History
        print_banner(4, "Inspect JSON Incident & Remediation History")
        with open(history_file, "r", encoding="utf-8") as f:
            records = json.load(f)
        print(json.dumps(records, indent=2))

        event_types = {rec["event_type"] for rec in records}
        assert "SERVICE_DOWN" in event_types
        assert "DIAGNOSIS_COMPLETED" in event_types
        assert "REMEDIATION_ATTEMPTED" in event_types
        assert "REMEDIATION_SUCCEEDED" in event_types
        assert "SERVICE_RECOVERED" in event_types

        print("\n" + "=" * 80)
        print(" ALL CLOSED-LOOP DIAGNOSIS & REMEDIATION CHECKS PASSED!")
        print("=" * 80)
    finally:
        server.shutdown()
        thread.join(timeout=2)
        injector.stop("postgres")


if __name__ == "__main__":
    main()
