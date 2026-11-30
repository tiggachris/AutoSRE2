"""Unit tests for the AutoSRE dashboard data collector and incident queries."""
import json
import subprocess
from collections import deque
from unittest import mock
import pytest

from app.config import Config
from app.dashboard import (
    collect_dashboard_snapshot,
    inspect_docker_containers,
    load_incidents,
    query_incidents,
    sample_host_resources,
)


def test_sample_host_resources_reads_psutil_and_thresholds():
    """Verify host CPU, RAM, and disk metrics compute threshold warnings accurately."""
    fake_mem = mock.MagicMock(percent=88.5, used=14 * (1024 ** 3), total=16 * (1024 ** 3))
    fake_disk = mock.MagicMock(percent=52.0, used=200 * (1024 ** 3), total=400 * (1024 ** 3))

    with mock.patch("app.dashboard.psutil.cpu_percent", return_value=82.3), \
         mock.patch("app.dashboard.psutil.virtual_memory", return_value=fake_mem), \
         mock.patch("app.dashboard.psutil.disk_usage", return_value=fake_disk):
        res = sample_host_resources(cpu_threshold=80.0, memory_threshold=85.0, disk_threshold=90.0)

    assert res["cpu"]["percent"] == 82.3
    assert res["cpu"]["warning"] is True
    assert res["memory"]["percent"] == 88.5
    assert res["memory"]["warning"] is True
    assert res["memory"]["used_gb"] == 14.0
    assert res["memory"]["total_gb"] == 16.0
    assert res["disk"]["percent"] == 52.0
    assert res["disk"]["warning"] is False


def test_sample_host_resources_handles_disk_error():
    """Verify inaccessible disk path falls back cleanly to zero metrics."""
    fake_mem = mock.MagicMock(percent=40.0, used=4 * (1024 ** 3), total=16 * (1024 ** 3))

    with mock.patch("app.dashboard.psutil.cpu_percent", return_value=15.0), \
         mock.patch("app.dashboard.psutil.virtual_memory", return_value=fake_mem), \
         mock.patch("app.dashboard.psutil.disk_usage", side_effect=OSError("unavailable")):
        res = sample_host_resources()

    assert res["disk"]["percent"] == 0.0
    assert res["disk"]["used_gb"] == 0.0
    assert res["disk"]["total_gb"] == 0.0
    assert res["disk"]["warning"] is False


def test_inspect_docker_containers_handles_missing_cli():
    """Verify Docker inspection marks containers unavailable when CLI is missing."""
    with mock.patch("app.dashboard.shutil.which", return_value=None):
        containers = inspect_docker_containers(["autosre-web", "autosre-postgres"])

    assert len(containers) == 2
    assert containers["autosre-web"]["status"] == "docker_unavailable"
    assert containers["autosre-web"]["running"] is False


def test_inspect_docker_containers_handles_windows_pipe_error_and_running():
    """Verify Docker inspection classifies running JSON and Windows daemon pipe errors."""
    running_stdout = json.dumps([
        {"Id": "abc1234567890", "State": {"Status": "running", "Running": True, "ExitCode": 0}, "RestartCount": 2}
    ])
    win_err = (
        'error during connect: Get "http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/v1.51/containers/x/json": '
        "open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified."
    )

    def fake_runner(cmd, **kwargs):
        name = cmd[-1]
        if name == "autosre-web":
            return subprocess.CompletedProcess(cmd, 0, stdout=running_stdout, stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=win_err)

    with mock.patch("app.dashboard.shutil.which", return_value="docker"):
        containers = inspect_docker_containers(
            ["autosre-web", "autosre-postgres"], command_runner=fake_runner
        )

    assert containers["autosre-web"]["running"] is True
    assert containers["autosre-web"]["status"] == "running"
    assert containers["autosre-web"]["restart_count"] == 2
    assert containers["autosre-postgres"]["running"] is False
    assert containers["autosre-postgres"]["status"] == "docker_unavailable"


def test_load_and_query_incidents_edge_cases(tmp_path):
    """Verify incident loading handles missing/corrupt files and filters correctly."""
    missing = tmp_path / "missing.json"
    assert load_incidents(str(missing)) == []

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    assert load_incidents(str(corrupt)) == []

    records = [
        {
            "timestamp": "2026-11-30T10:00:00",
            "affected_service": "postgresql",
            "event_type": "SERVICE_DOWN",
            "severity": "CRITICAL",
            "description": "Connection refused on 5434",
        },
        {
            "timestamp": "2026-11-30T10:01:00",
            "affected_service": "system:cpu",
            "event_type": "RESOURCE_WARNING",
            "severity": "WARNING",
            "description": "CPU exceeded 80%",
        },
        {
            "timestamp": "2026-11-30T10:02:00",
            "affected_service": "postgresql",
            "event_type": "SERVICE_RECOVERED",
            "severity": "INFO",
            "description": "Service recovered",
        },
    ]
    valid = tmp_path / "incidents.json"
    valid.write_text(json.dumps(records), encoding="utf-8")

    # Returns newest first
    all_items = query_incidents(str(valid))
    assert [r["event_type"] for r in all_items] == [
        "SERVICE_RECOVERED",
        "RESOURCE_WARNING",
        "SERVICE_DOWN",
    ]
    assert len(query_incidents(str(valid), severity="critical")) == 1
    assert len(query_incidents(str(valid), service="postgresql")) == 2
    assert len(query_incidents(str(valid), search="80%")) == 1
    assert len(query_incidents(str(valid), limit=2)) == 2
    assert query_incidents(str(valid), limit=0) == []


def test_collect_dashboard_snapshot_computes_consistent_summary(tmp_path):
    """Verify snapshot reconciles service health, finding text, and probe history."""
    history = deque(maxlen=24)
    incident_file = tmp_path / "incidents.json"
    incident_file.write_text("[]", encoding="utf-8")

    with mock.patch("app.dashboard.check_db_health", return_value={"status": "healthy", "database": "connected", "latency_ms": 2.4}), \
         mock.patch("app.dashboard.inspect_docker_containers", return_value={
             "autosre-web": {"name": "autosre-web", "running": True, "status": "running", "restart_count": 0, "error": None},
             "autosre-postgres": {"name": "autosre-postgres", "running": True, "status": "running", "restart_count": 0, "error": None},
         }), \
         mock.patch("app.dashboard.sample_host_resources", return_value={
             "cpu": {"percent": 25.0, "threshold": 80.0, "warning": False},
             "memory": {"percent": 50.0, "threshold": 85.0, "warning": False, "used_gb": 8.0, "total_gb": 16.0},
             "disk": {"percent": 60.0, "threshold": 90.0, "warning": False, "used_gb": 240.0, "total_gb": 400.0},
         }):
        snap = collect_dashboard_snapshot(
            Config(),
            incident_file=str(incident_file),
            probe_history=history,
            record_probe=True,
        )

    assert snap["overall_status"] == "healthy"
    assert snap["summary"]["healthy_services"] == 2
    assert snap["summary"]["total_services"] == 2
    assert snap["summary"]["running_containers"] == 2
    assert snap["summary"]["total_containers"] == 2
    assert snap["summary"]["total_incidents"] == 0
    assert len(snap["probe_history"]) == 1
    assert snap["probe_history"][0]["db_latency_ms"] == 2.4
