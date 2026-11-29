"""Unit tests for Incident History Logging (Day 3)."""
import json
import os
import tempfile
from datetime import datetime
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.events import EventLogger, EventType, Severity
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.incident_history import IncidentHistory, IncidentRecord
from unittest import mock


def test_incident_record_to_dict():
    """Verify IncidentRecord serialization."""
    rec = IncidentRecord(
        timestamp="2026-11-29T10:00:00",
        affected_service="postgresql",
        event_type="SERVICE_DOWN",
        severity="CRITICAL",
        description="Connection refused",
        details={"port": 5434},
    )
    d = rec.to_dict()
    assert d["timestamp"] == "2026-11-29T10:00:00"
    assert d["affected_service"] == "postgresql"
    assert d["event_type"] == "SERVICE_DOWN"
    assert d["severity"] == "CRITICAL"
    assert d["description"] == "Connection refused"
    assert d["details"] == {"port": 5434}


def test_incident_history_record_and_persistence():
    """Verify IncidentHistory creates file, appends records, and reloads."""
    with tempfile.TemporaryDirectory() as tmpdir:
        json_path = os.path.join(tmpdir, "history", "incidents.json")
        history = IncidentHistory(history_file=json_path)

        assert history.get_records() == []
        assert not os.path.exists(json_path)

        # Record failure event
        r1 = history.record_incident(
            affected_service="postgresql",
            event_type="SERVICE_DOWN",
            severity="CRITICAL",
            description="Database connection refused",
            timestamp=datetime(2026, 11, 29, 10, 0, 0),
        )

        assert os.path.exists(json_path)
        assert len(history.get_records()) == 1
        assert history.get_records()[0]["affected_service"] == "postgresql"
        assert history.get_records()[0]["event_type"] == "SERVICE_DOWN"

        # Record recovery event
        r2 = history.record_incident(
            affected_service="postgresql",
            event_type="SERVICE_RECOVERED",
            severity="INFO",
            description="Database recovered",
            timestamp=datetime(2026, 11, 29, 10, 1, 0),
        )

        assert len(history.get_records()) == 2

        # Verify disk JSON file content
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert len(data) == 2
        assert data[0]["event_type"] == "SERVICE_DOWN"
        assert data[1]["event_type"] == "SERVICE_RECOVERED"

        # Reload from another instance
        reloaded = IncidentHistory(history_file=json_path)
        assert len(reloaded.get_records()) == 2
        assert reloaded.get_records()[0]["severity"] == "CRITICAL"
        assert reloaded.get_records()[1]["severity"] == "INFO"


def test_event_logger_integration_with_incident_history():
    """Verify EventLogger passes events to IncidentHistory while preserving monitor.log."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = os.path.join(tmpdir, "monitor.log")
        json_file = os.path.join(tmpdir, "incident_history.json")

        history = IncidentHistory(history_file=json_file)
        logger = EventLogger(log_file=log_file, incident_history=history)

        logger.log_event(
            service="postgresql",
            event_type=EventType.SERVICE_DOWN,
            severity=Severity.CRITICAL,
            description="Connection failed",
        )

        # Verify standard text log was written
        assert os.path.exists(log_file)
        with open(log_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
        assert len(lines) == 1
        assert "[CRITICAL] [SERVICE_DOWN] [postgresql]" in lines[0]

        # Verify JSON incident history was written
        assert os.path.exists(json_file)
        with open(json_file, "r", encoding="utf-8") as f:
            records = json.load(f)
        assert len(records) == 1
        assert records[0]["affected_service"] == "postgresql"
        assert records[0]["event_type"] == "SERVICE_DOWN"
        assert records[0]["severity"] == "CRITICAL"
        assert records[0]["description"] == "Connection failed"


def test_engine_incident_history_deduplication():
    """Verify MonitoringEngine prevents duplicate entries in incident history during unchanged cycles."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = os.path.join(tmpdir, "monitor.log")
        json_file = os.path.join(tmpdir, "incidents.json")

        config = MonitorConfig(log_file=log_file, incident_history_file=json_file)
        history = IncidentHistory(history_file=json_file)
        logger = EventLogger(log_file=log_file, incident_history=history)
        health_checker = mock.MagicMock(spec=ServiceHealthChecker)

        engine = MonitoringEngine(
            config=config,
            health_checker=health_checker,
            event_logger=logger,
            incident_history=history,
        )

        healthy_svc = {
            "postgresql": ServiceStatus(name="postgresql", healthy=True, status="healthy")
        }
        unhealthy_svc = {
            "postgresql": ServiceStatus(name="postgresql", healthy=False, status="unhealthy", error="DB down")
        }

        # Cycle 1: Baseline healthy -> 0 records
        engine._process_service_transitions(healthy_svc)
        assert len(history.get_records()) == 0

        # Cycle 2: Failure occurs -> 1 record added
        engine._process_service_transitions(unhealthy_svc)
        assert len(history.get_records()) == 1
        assert history.get_records()[-1]["event_type"] == "SERVICE_DOWN"

        # Cycle 3: Failure persists -> deduplication ensures NO new record added
        engine._process_service_transitions(unhealthy_svc)
        assert len(history.get_records()) == 1

        # Cycle 4: Recovery occurs -> 1 recovery record added
        engine._process_service_transitions(healthy_svc)
        assert len(history.get_records()) == 2
        assert history.get_records()[-1]["event_type"] == "SERVICE_RECOVERED"
        assert history.get_records()[-1]["severity"] == "INFO"

        # Cycle 5: Healthy persists -> NO new record added
        engine._process_service_transitions(healthy_svc)
        assert len(history.get_records()) == 2
