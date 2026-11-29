"""Unit tests for Docker container monitor."""
import json
import subprocess
from unittest import mock
import pytest
from monitor.docker_monitor import ContainerStatus, DockerMonitor


def test_is_docker_installed_false():
    """Verify is_docker_installed returns False when docker not in PATH."""
    monitor = DockerMonitor()
    with mock.patch("shutil.which", return_value=None):
        assert monitor.is_docker_installed() is False


def test_inspect_container_docker_not_installed():
    """Verify inspect_container handles missing docker executable."""
    monitor = DockerMonitor()
    with mock.patch("shutil.which", return_value=None):
        status = monitor.inspect_container("autosre-web")
        assert status.running is False
        assert status.status == "docker_unavailable"
        assert "not found" in status.details["error"]


def test_inspect_container_running():
    """Verify inspect_container parses running container inspect payload."""
    inspect_data = [
        {
            "Id": "abc1234567890",
            "State": {
                "Status": "running",
                "Running": True,
                "ExitCode": 0,
                "StartedAt": "2026-11-25T08:00:00Z",
            },
            "RestartCount": 1,
        }
    ]

    mock_proc = mock.MagicMock(
        returncode=0,
        stdout=json.dumps(inspect_data),
        stderr="",
    )

    runner = mock.MagicMock(return_value=mock_proc)
    monitor = DockerMonitor(command_runner=runner)

    with mock.patch.object(monitor, "is_docker_installed", return_value=True):
        status = monitor.inspect_container("autosre-web")
        assert status.name == "autosre-web"
        assert status.running is True
        assert status.status == "running"
        assert status.restart_count == 1
        assert status.exit_code == 0


def test_inspect_container_stopped():
    """Verify inspect_container parses exited container inspect payload."""
    inspect_data = [
        {
            "Id": "def9876543210",
            "State": {
                "Status": "exited",
                "Running": False,
                "ExitCode": 137,
                "StartedAt": "2026-11-25T07:00:00Z",
            },
            "RestartCount": 3,
        }
    ]

    mock_proc = mock.MagicMock(
        returncode=0,
        stdout=json.dumps(inspect_data),
        stderr="",
    )

    runner = mock.MagicMock(return_value=mock_proc)
    monitor = DockerMonitor(command_runner=runner)

    with mock.patch.object(monitor, "is_docker_installed", return_value=True):
        status = monitor.inspect_container("autosre-postgres")
        assert status.name == "autosre-postgres"
        assert status.running is False
        assert status.status == "exited"
        assert status.exit_code == 137
        assert status.restart_count == 3


@pytest.mark.parametrize(
    "stderr_msg",
    [
        "Cannot connect to the Docker daemon at unix:///var/run/docker.sock",
        'error during connect: Get "http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/v1.51/containers/autosre-web/json": open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.',
        "failed to connect to the docker API at npipe:////./pipe/docker_engine",
        "Is the docker daemon running?",
    ],
)
def test_inspect_container_daemon_unreachable(stderr_msg):
    """Verify inspect_container handles unreachable docker daemon across OSes."""
    mock_proc = mock.MagicMock(
        returncode=1,
        stdout="",
        stderr=stderr_msg,
    )

    runner = mock.MagicMock(return_value=mock_proc)
    monitor = DockerMonitor(command_runner=runner)

    with mock.patch.object(monitor, "is_docker_installed", return_value=True):
        status = monitor.inspect_container("autosre-web")
        assert status.running is False
        assert status.status == "docker_unavailable"
        assert status.state == "daemon_unreachable"


def test_inspect_container_not_found():
    """Verify inspect_container handles nonexistent container."""
    mock_proc = mock.MagicMock(
        returncode=1,
        stdout="",
        stderr="Error response from daemon: No such container: unknown-container",
    )

    runner = mock.MagicMock(return_value=mock_proc)
    monitor = DockerMonitor(command_runner=runner)

    with mock.patch.object(monitor, "is_docker_installed", return_value=True):
        status = monitor.inspect_container("unknown-container")
        assert status.running is False
        assert status.status == "not_found"


def test_check_all_containers():
    """Verify check_all iterates over configured container names."""
    monitor = DockerMonitor()
    with mock.patch.object(monitor, "inspect_container") as mock_inspect:
        mock_inspect.return_value = ContainerStatus(name="c", running=True, status="running")
        res = monitor.check_all(["c1", "c2"])
        assert len(res) == 2
        assert "c1" in res
        assert "c2" in res
