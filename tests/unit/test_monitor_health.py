"""Unit tests for ServiceHealthChecker."""
from unittest import mock
import psycopg2
import pytest
import requests
from monitor.config import MonitorConfig
from monitor.health import ServiceHealthChecker


def test_check_flask_app_healthy():
    """Verify Flask health check passes with 200 OK and healthy JSON."""
    mock_resp = mock.MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"status": "healthy", "service": "AutoSRE"}

    checker = ServiceHealthChecker()
    with mock.patch("requests.get", return_value=mock_resp):
        res = checker.check_flask_app()
        assert res.healthy is True
        assert res.status == "healthy"
        assert res.latency_ms is not None
        assert res.error is None
        assert res.details["status_code"] == 200


def test_check_flask_app_unhealthy_status_payload():
    """Verify Flask check marks unhealthy when response JSON reports degraded status."""
    mock_resp = mock.MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"status": "unhealthy", "database": "disconnected"}

    checker = ServiceHealthChecker()
    with mock.patch("requests.get", return_value=mock_resp):
        res = checker.check_flask_app()
        assert res.healthy is False
        assert res.status == "unhealthy"
        assert "unhealthy" in res.error


def test_check_flask_app_503_error():
    """Verify Flask check marks unhealthy when 503 is returned."""
    mock_resp = mock.MagicMock()
    mock_resp.status_code = 503
    mock_resp.json.side_effect = ValueError("Not JSON")
    mock_resp.text = "Service Unavailable"

    checker = ServiceHealthChecker()
    with mock.patch("requests.get", return_value=mock_resp):
        res = checker.check_flask_app()
        assert res.healthy is False
        assert "503" in res.error


def test_check_flask_app_connection_error():
    """Verify Flask check catches ConnectionError."""
    checker = ServiceHealthChecker()
    with mock.patch("requests.get", side_effect=requests.exceptions.ConnectionError("Refused")):
        res = checker.check_flask_app()
        assert res.healthy is False
        assert "Connection refused" in res.error


def test_check_flask_app_timeout():
    """Verify Flask check catches Timeout."""
    checker = ServiceHealthChecker()
    with mock.patch("requests.get", side_effect=requests.exceptions.Timeout("Timed out")):
        res = checker.check_flask_app()
        assert res.healthy is False
        assert "timed out" in res.error


def test_check_postgres_healthy():
    """Verify PostgreSQL check succeeds when connection and SELECT 1 pass."""
    mock_conn = mock.MagicMock()
    mock_cur = mock.MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_cur.fetchone.return_value = (1,)

    checker = ServiceHealthChecker()
    with mock.patch("psycopg2.connect", return_value=mock_conn):
        res = checker.check_postgres()
        assert res.healthy is True
        assert res.status == "healthy"
        assert res.latency_ms is not None
        assert res.error is None
        mock_conn.close.assert_called_once()


def test_check_postgres_operational_error():
    """Verify PostgreSQL check marks unhealthy on OperationalError."""
    checker = ServiceHealthChecker()
    with mock.patch("psycopg2.connect", side_effect=psycopg2.OperationalError("server closed the connection")):
        res = checker.check_postgres()
        assert res.healthy is False
        assert res.status == "unhealthy"
        assert "server closed the connection" in res.error


def test_check_all():
    """Verify check_all runs both checks."""
    checker = ServiceHealthChecker()
    with mock.patch.object(checker, "check_flask_app") as mock_flask, \
         mock.patch.object(checker, "check_postgres") as mock_pg:
        mock_flask.return_value = mock.MagicMock(healthy=True)
        mock_pg.return_value = mock.MagicMock(healthy=True)

        res = checker.check_all()
        assert "flask_app" in res
        assert "postgresql" in res
