"""Unit tests for monitoring event logging and tracking."""
import os
import tempfile
from datetime import datetime
import pytest
from monitor.events import EventLogger, EventType, MonitoringEvent, Severity


def test_monitoring_event_to_log_line():
    """Verify log line formatting for MonitoringEvent."""
    ts = datetime(2026, 11, 25, 8, 30, 0)
    event = MonitoringEvent(
        timestamp=ts,
        service="postgresql",
        event_type=EventType.SERVICE_DOWN,
        severity=Severity.CRITICAL,
        description="Database connection refused",
    )
    line = event.to_log_line()
    assert "2026-11-25 08:30:00" in line
    assert "[CRITICAL]" in line
    assert "[SERVICE_DOWN]" in line
    assert "[postgresql]" in line
    assert "Database connection refused" in line


def test_event_logger_file_and_failure_count():
    """Verify EventLogger records events to file and tracks failure counts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = os.path.join(tmpdir, "subdir", "test_events.log")
        logger = EventLogger(log_file=log_path)

        # Log an INFO event
        e1 = logger.log_event(
            service="flask_app",
            event_type=EventType.MONITOR_LIFECYCLE,
            severity=Severity.INFO,
            description="Monitor started",
        )
        assert logger.total_failure_events == 0

        # Log a CRITICAL event
        e2 = logger.log_event(
            service="postgresql",
            event_type=EventType.SERVICE_DOWN,
            severity=Severity.CRITICAL,
            description="Connection failed",
        )
        assert logger.total_failure_events == 1

        # Log a WARNING event
        e3 = logger.log_event(
            service="system:cpu",
            event_type=EventType.RESOURCE_WARNING,
            severity=Severity.WARNING,
            description="CPU high",
        )
        assert logger.total_failure_events == 2

        # Verify file contents
        assert os.path.exists(log_path)
        with open(log_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        assert len(lines) == 3
        assert "Monitor started" in lines[0]
        assert "Connection failed" in lines[1]
        assert "CPU high" in lines[2]

        # Verify recent events
        recent = logger.get_recent_events(limit=2)
        assert len(recent) == 2
        assert recent[0] == e2
        assert recent[1] == e3


@pytest.mark.parametrize("limit", [0, -1, -10])
def test_event_logger_get_recent_events_non_positive_limit(limit):
    """Verify get_recent_events returns empty list when limit is zero or negative."""
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = os.path.join(tmpdir, "test_events.log")
        logger = EventLogger(log_file=log_path)
        logger.log_event(
            service="flask_app",
            event_type=EventType.MONITOR_LIFECYCLE,
            severity=Severity.INFO,
            description="Monitor started",
        )
        logger.log_event(
            service="postgresql",
            event_type=EventType.SERVICE_DOWN,
            severity=Severity.CRITICAL,
            description="Connection failed",
        )

        assert logger.get_recent_events(limit=limit) == []
