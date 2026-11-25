"""Unit tests for failure_injector.py."""
import subprocess
from unittest import mock
import pytest
from failure_injector import (
    DockerServiceController,
    FailureInjector,
    LocalServiceController,
    SafeguardViolationError,
    TARGET_MAP,
    build_parser,
    validate_target,
)


def test_safeguard_valid_targets():
    """Verify authorized targets resolve correctly."""
    t_pg = validate_target("postgres")
    assert t_pg["canonical"] == "postgres"
    assert t_pg["container_name"] == "autosre-postgres"

    t_pg_alias = validate_target("autosre-postgres")
    assert t_pg_alias["canonical"] == "postgres"

    t_flask = validate_target("flask")
    assert t_flask["canonical"] == "flask"
    assert t_flask["container_name"] == "autosre-web"

    t_web_alias = validate_target("autosre-web")
    assert t_web_alias["canonical"] == "flask"


def test_safeguard_blocks_unauthorized_targets():
    """Verify unauthorized targets trigger SafeguardViolationError."""
    unauthorized = ["redis", "nginx", "mongo", "production-db", "root", "system"]
    for target in unauthorized:
        with pytest.raises(SafeguardViolationError) as exc_info:
            validate_target(target)
        assert "NOT an authorized AutoSRE service" in str(exc_info.value)


def test_docker_controller_availability():
    """Verify is_docker_available responds correctly."""
    mock_runner = mock.MagicMock()
    mock_runner.return_value = mock.MagicMock(returncode=0, stdout="24.0.5\n")

    controller = DockerServiceController(command_runner=mock_runner)
    with mock.patch("shutil.which", return_value="/usr/bin/docker"):
        assert controller.is_docker_available() is True

    with mock.patch("shutil.which", return_value=None):
        assert controller.is_docker_available() is False


def test_docker_controller_commands():
    """Verify stop, start, restart, and status invoke expected Docker CLI commands."""
    mock_runner = mock.MagicMock()
    mock_runner.return_value = mock.MagicMock(returncode=0, stdout="running\n", stderr="")

    controller = DockerServiceController(command_runner=mock_runner)

    # Stop
    ok, msg = controller.stop_container("autosre-postgres", timeout=5)
    assert ok is True
    assert "stopped successfully" in msg
    mock_runner.assert_called_with(
        ["docker", "stop", "-t", "5", "autosre-postgres"],
        capture_output=True,
        text=True,
        timeout=10,
    )

    # Start
    ok, msg = controller.start_container("autosre-postgres")
    assert ok is True
    assert "started successfully" in msg
    mock_runner.assert_called_with(
        ["docker", "start", "autosre-postgres"],
        capture_output=True,
        text=True,
        timeout=15,
    )

    # Restart
    ok, msg = controller.restart_container("autosre-postgres", timeout=5)
    assert ok is True
    assert "restarted successfully" in msg

    # Status
    st = controller.get_container_status("autosre-postgres")
    assert st == "running"


def test_failure_injector_docker_mode():
    """Verify FailureInjector coordinates DockerServiceController when in docker mode."""
    mock_docker = mock.MagicMock(spec=DockerServiceController)
    mock_docker.is_docker_available.return_value = True
    mock_docker.stop_container.return_value = (True, "Stopped")
    mock_docker.start_container.return_value = (True, "Started")
    mock_docker.restart_container.return_value = (True, "Restarted")
    mock_docker.get_container_status.return_value = "running"

    injector = FailureInjector(mode="docker", docker_controller=mock_docker)

    # Stop postgres
    ok, msg = injector.stop("postgres")
    assert ok is True
    mock_docker.stop_container.assert_called_once_with("autosre-postgres")

    # Start postgres
    ok, msg = injector.start("postgres")
    assert ok is True
    mock_docker.start_container.assert_called_once_with("autosre-postgres")

    # Restart flask
    ok, msg = injector.restart("flask")
    assert ok is True
    mock_docker.restart_container.assert_called_once_with("autosre-web")

    # Status
    statuses = injector.status()
    assert statuses["postgres"] == "running"
    assert statuses["flask"] == "running"


def test_failure_injector_local_fallback_mode():
    """Verify FailureInjector coordinates LocalServiceController in local mode."""
    mock_local = mock.MagicMock(spec=LocalServiceController)
    mock_local.stop_postgres.return_value = (True, "PG stopped")
    mock_local.start_postgres.return_value = (True, "PG started")
    mock_local.get_postgres_status.return_value = "running"
    mock_local.stop_flask.return_value = (True, "Flask stopped")
    mock_local.start_flask.return_value = (True, "Flask started")
    mock_local.get_flask_status.return_value = "running"

    injector = FailureInjector(mode="local", local_controller=mock_local)

    # Stop postgres
    ok, msg = injector.stop("postgres")
    assert ok is True
    mock_local.stop_postgres.assert_called_once()

    # Start postgres
    ok, msg = injector.start("postgres")
    assert ok is True
    mock_local.start_postgres.assert_called_once_with(port=5434)

    # Stop flask
    ok, msg = injector.stop("flask")
    assert ok is True
    mock_local.stop_flask.assert_called_once()

    # Start flask
    ok, msg = injector.start("flask")
    assert ok is True
    mock_local.start_flask.assert_called_once()


def test_failure_injector_safeguard_rejection():
    """Verify FailureInjector rejects unauthorized targets before controller invocation."""
    mock_docker = mock.MagicMock()
    injector = FailureInjector(mode="docker", docker_controller=mock_docker)

    with pytest.raises(SafeguardViolationError):
        injector.stop("malicious-container")

    mock_docker.stop_container.assert_not_called()


def test_cli_parser():
    """Verify CLI argument parser configuration."""
    parser = build_parser()
    args = parser.parse_args(["stop", "postgres"])
    assert args.action == "stop"
    assert args.target == "postgres"
    assert args.mode == "auto"

    args2 = parser.parse_args(["status"])
    assert args2.action == "status"
    assert args2.target is None
