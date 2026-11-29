"""Docker container status monitoring module."""
import json
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from monitor.config import MonitorConfig


_DAEMON_UNREACHABLE_MARKERS = (
    "cannot connect",
    "is the docker daemon running",
    "error during connect",
    "failed to connect to the docker api",
    "dockerdesktoplinuxengine",
    "pipe/docker_engine",
)


def _is_daemon_unreachable(stderr: str) -> bool:
    """Return True when Docker CLI stderr indicates the daemon is unreachable."""
    err_lower = stderr.lower()
    return any(marker in err_lower for marker in _DAEMON_UNREACHABLE_MARKERS)


@dataclass
class ContainerStatus:
    """Status details for a monitored Docker container."""
    name: str
    running: bool
    status: str  # "running", "exited", "restarting", "not_found", "docker_unavailable"
    state: str = "unknown"
    restart_count: int = 0
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


class DockerMonitor:
    """Monitors container status and restart counts via Docker CLI."""

    def __init__(
        self,
        config: Optional[MonitorConfig] = None,
        command_runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    ):
        self.config = config or MonitorConfig()
        self._command_runner = command_runner or subprocess.run
        self.docker_available: Optional[bool] = None

    def is_docker_installed(self) -> bool:
        """Check if docker executable is present in PATH."""
        return shutil.which("docker") is not None

    def inspect_container(self, container_name: str) -> ContainerStatus:
        """Inspect a single container and extract its runtime state."""
        if not self.is_docker_installed():
            return ContainerStatus(
                name=container_name,
                running=False,
                status="docker_unavailable",
                state="docker_not_installed",
                details={"error": "Docker CLI not found in PATH"},
            )

        try:
            res = self._command_runner(
                ["docker", "inspect", container_name],
                capture_output=True,
                text=True,
                timeout=5,
            )

            if res.returncode != 0:
                err = res.stderr.strip()
                if _is_daemon_unreachable(err):
                    return ContainerStatus(
                        name=container_name,
                        running=False,
                        status="docker_unavailable",
                        state="daemon_unreachable",
                        details={"error": err},
                    )
                # Container does not exist
                return ContainerStatus(
                    name=container_name,
                    running=False,
                    status="not_found",
                    state="not_found",
                    details={"error": err},
                )

            data = json.loads(res.stdout)
            if not data or not isinstance(data, list):
                return ContainerStatus(
                    name=container_name,
                    running=False,
                    status="not_found",
                    state="invalid_inspect_payload",
                )

            info = data[0]
            state_info = info.get("State", {})
            status_str = state_info.get("Status", "unknown")
            is_running = state_info.get("Running", False)
            restart_count = info.get("RestartCount", 0)
            exit_code = state_info.get("ExitCode")
            started_at = state_info.get("StartedAt")

            return ContainerStatus(
                name=container_name,
                running=is_running,
                status=status_str,
                state=status_str,
                restart_count=restart_count,
                exit_code=exit_code,
                started_at=started_at,
                details={"id": info.get("Id", "")[:12]},
            )

        except subprocess.TimeoutExpired:
            return ContainerStatus(
                name=container_name,
                running=False,
                status="docker_unavailable",
                state="timeout",
                details={"error": "Docker command timed out"},
            )
        except Exception as e:
            return ContainerStatus(
                name=container_name,
                running=False,
                status="docker_unavailable",
                state="error",
                details={"error": str(e)},
            )

    def check_all(self, containers: Optional[List[str]] = None) -> Dict[str, ContainerStatus]:
        """Inspect all configured containers."""
        target_containers = containers or self.config.containers
        return {name: self.inspect_container(name) for name in target_containers}
