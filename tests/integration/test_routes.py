"""Integration tests for Flask application routes."""
import json
from unittest import mock


def test_homepage_endpoint(client):
    """Verify GET / returns 200 with HTML or JSON welcoming to AutoSRE."""
    response = client.get("/")
    assert response.status_code == 200
    if response.is_json:
        data = response.get_json()
        assert data["service"] == "AutoSRE"
        assert "Autonomous Site Reliability Engineering" in data["message"]
    else:
        assert b"AutoSRE" in response.data
        assert b"Service Health Overview" in response.data


def test_dashboard_overview_endpoint(client):
    """Verify GET /api/overview returns live snapshot JSON with reconciled counts."""
    fake_snap = {
        "overall_status": "degraded",
        "finding": "PostgreSQL is unreachable on localhost:5434",
        "checked_at": "2026-11-30T11:15:00",
        "app": {"service": "AutoSRE", "version": "0.1.0", "env": "testing", "db_host": "localhost", "db_port": 5434, "db_name": "autosre_db"},
        "summary": {
            "healthy_services": 1,
            "total_services": 2,
            "running_containers": 0,
            "total_containers": 2,
            "total_incidents": 0,
            "critical_incidents": 0,
            "warning_incidents": 0,
            "info_incidents": 0,
        },
        "services": [],
        "containers": [],
        "resources": {
            "cpu": {"percent": 20.0, "threshold": 80.0, "warning": False},
            "memory": {"percent": 40.0, "threshold": 85.0, "warning": False, "used_gb": 6.4, "total_gb": 16.0},
            "disk": {"percent": 50.0, "threshold": 90.0, "warning": False, "used_gb": 200.0, "total_gb": 400.0},
        },
        "incidents": [],
        "probe_history": [],
    }
    with mock.patch("app.routes.collect_dashboard_snapshot", return_value=fake_snap):
        response = client.get("/api/overview")
    assert response.status_code == 200
    assert response.is_json
    data = response.get_json()
    assert data["overall_status"] == "degraded"
    assert data["summary"]["healthy_services"] == 1


def test_dashboard_manual_check_endpoint(client):
    """Verify POST /api/check executes a probe and returns updated overview JSON."""
    with mock.patch("app.routes.collect_dashboard_snapshot", return_value={"overall_status": "healthy", "probe_history": [{"label": "11:15:00", "cpu_percent": 18.0, "db_latency_ms": 1.2}]}) as mocked:
        response = client.post("/api/check")
    assert response.status_code == 200
    assert response.is_json
    assert mocked.call_args.kwargs.get("record_probe") is True


def test_dashboard_incidents_endpoint_filtering_and_validation(client, tmp_path):
    """Verify GET /api/incidents filters records and rejects invalid limits."""
    inc_file = tmp_path / "incident_history.json"
    inc_file.write_text(
        json.dumps([
            {"timestamp": "2026-11-30T10:00:00", "affected_service": "postgresql", "event_type": "SERVICE_DOWN", "severity": "CRITICAL", "description": "DB down"},
            {"timestamp": "2026-11-30T10:01:00", "affected_service": "postgresql", "event_type": "SERVICE_RECOVERED", "severity": "INFO", "description": "DB up"},
        ]),
        encoding="utf-8",
    )
    client.application.config["INCIDENT_HISTORY_FILE"] = str(inc_file)

    res = client.get("/api/incidents?severity=CRITICAL")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 2
    assert data["count"] == 1
    assert data["incidents"][0]["severity"] == "CRITICAL"

    bad = client.get("/api/incidents?limit=-1")
    assert bad.status_code == 400


def test_health_endpoint_healthy(client):
    """Verify GET /health returns 200 when database is healthy."""
    mock_health = {
        "status": "healthy",
        "database": "connected",
        "latency_ms": 1.25,
    }
    with mock.patch("app.routes.check_db_health", return_value=mock_health):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.is_json
        data = response.get_json()
        assert data["status"] == "healthy"
        assert data["service"] == "AutoSRE"
        assert data["database"]["status"] == "healthy"
        assert data["database"]["database"] == "connected"
        assert data["database"]["latency_ms"] == 1.25


def test_health_endpoint_unhealthy(client):
    """Verify GET /health returns 503 when database is down."""
    mock_health = {
        "status": "unhealthy",
        "database": "disconnected",
        "error": "Connection refused",
    }
    with mock.patch("app.routes.check_db_health", return_value=mock_health):
        response = client.get("/health")
        assert response.status_code == 503
        assert response.is_json
        data = response.get_json()
        assert data["status"] == "unhealthy"
        assert data["service"] == "AutoSRE"
        assert data["database"]["status"] == "unhealthy"
        assert "Connection refused" in data["database"]["error"]


def test_404_not_found(client):
    """Verify 404 response for nonexistent routes."""
    response = client.get("/non-existent-endpoint")
    assert response.status_code == 404
    assert response.is_json
    data = response.get_json()
    assert data["error"] == "Not Found"


def test_500_internal_server_error(app):
    """Verify 500 response when an unhandled server error occurs."""
    app.testing = False
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.route("/force-error")
    def force_error():
        raise RuntimeError("Simulated internal error")

    test_client = app.test_client()
    response = test_client.get("/force-error")
    assert response.status_code == 500
    assert response.is_json
    data = response.get_json()
    assert data["error"] == "Internal Server Error"
