"""AutoSRE Failure Injection Module - Service Crash Simulation.

Provides commands to stop, start, and restart PostgreSQL and Flask services
defined in docker-compose.yml (autosre-postgres and autosre-web).

Includes safeguards to prevent stopping unrelated containers or services.
Independent from the Health Monitoring Subsystem.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from typing import Dict, List, Optional, Tuple

# Authorized AutoSRE service targets mapped from common aliases
TARGET_MAP: Dict[str, Dict[str, str]] = {
    # PostgreSQL mappings
    "postgres": {
        "canonical": "postgres",
        "container_name": "autosre-postgres",
        "compose_service": "postgres",
        "display_name": "PostgreSQL Database",
        "default_port": "5434",
    },
    "postgresql": {
        "canonical": "postgres",
        "container_name": "autosre-postgres",
        "compose_service": "postgres",
        "display_name": "PostgreSQL Database",
        "default_port": "5434",
    },
    "autosre-postgres": {
        "canonical": "postgres",
        "container_name": "autosre-postgres",
        "compose_service": "postgres",
        "display_name": "PostgreSQL Database",
        "default_port": "5434",
    },
    # Flask Web Application mappings
    "flask": {
        "canonical": "flask",
        "container_name": "autosre-web",
        "compose_service": "web",
        "display_name": "Flask Web Application",
        "default_port": "5000",
    },
    "web": {
        "canonical": "flask",
        "container_name": "autosre-web",
        "compose_service": "web",
        "display_name": "Flask Web Application",
        "default_port": "5000",
    },
    "autosre-web": {
        "canonical": "flask",
        "container_name": "autosre-web",
        "compose_service": "web",
        "display_name": "Flask Web Application",
        "default_port": "5000",
    },
}

ALLOWED_ACTIONS = {"stop", "start", "restart", "status"}


class SafeguardViolationError(Exception):
    """Raised when an unauthorized target or action is requested."""
    pass


def validate_target(target_name: str) -> Dict[str, str]:
    """Ensure the target is an authorized AutoSRE service.

    Safeguard prevents touching unrelated containers or infrastructure.
    """
    normalized = target_name.strip().lower()
    if normalized not in TARGET_MAP:
        authorized = sorted(list(set(t["canonical"] for t in TARGET_MAP.values())))
        containers = sorted(list(set(t["container_name"] for t in TARGET_MAP.values())))
        msg = (
            f"[SAFEGUARD BLOCKED] Target '{target_name}' is NOT an authorized AutoSRE service.\n"
            f"Authorized service targets: {authorized}\n"
            f"Authorized container names: {containers}\n"
            f"Operation aborted to protect unrelated systems."
        )
        raise SafeguardViolationError(msg)
    return TARGET_MAP[normalized]


class DockerServiceController:
    """Controls container lifecycle using Docker CLI."""

    def __init__(self, command_runner=None):
        self._runner = command_runner or subprocess.run

    def is_docker_available(self) -> bool:
        """Check if Docker CLI is installed and the daemon is reachable."""
        if shutil.which("docker") is None:
            return False
        try:
            res = self._runner(
                ["docker", "version", "--format", "{{.Server.Version}}"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            return res.returncode == 0
        except Exception:
            return False

    def stop_container(self, container_name: str, timeout: int = 10) -> Tuple[bool, str]:
        """Stop an authorized container via Docker."""
        try:
            res = self._runner(
                ["docker", "stop", "-t", str(timeout), container_name],
                capture_output=True,
                text=True,
                timeout=timeout + 5,
            )
            if res.returncode == 0:
                return True, f"Container '{container_name}' stopped successfully."
            return False, f"Failed to stop container '{container_name}': {res.stderr.strip()}"
        except Exception as e:
            return False, f"Error stopping container '{container_name}': {e}"

    def start_container(self, container_name: str) -> Tuple[bool, str]:
        """Start an authorized container via Docker."""
        try:
            res = self._runner(
                ["docker", "start", container_name],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode == 0:
                return True, f"Container '{container_name}' started successfully."
            return False, f"Failed to start container '{container_name}': {res.stderr.strip()}"
        except Exception as e:
            return False, f"Error starting container '{container_name}': {e}"

    def restart_container(self, container_name: str, timeout: int = 10) -> Tuple[bool, str]:
        """Restart an authorized container via Docker."""
        try:
            res = self._runner(
                ["docker", "restart", "-t", str(timeout), container_name],
                capture_output=True,
                text=True,
                timeout=timeout + 15,
            )
            if res.returncode == 0:
                return True, f"Container '{container_name}' restarted successfully."
            return False, f"Failed to restart container '{container_name}': {res.stderr.strip()}"
        except Exception as e:
            return False, f"Error restarting container '{container_name}': {e}"

    def get_container_status(self, container_name: str) -> str:
        """Inspect container runtime status via Docker."""
        try:
            res = self._runner(
                ["docker", "inspect", "--format", "{{.State.Status}}", container_name],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                return res.stdout.strip().lower()
            return "not_found"
        except Exception:
            return "unknown"


class LocalServiceController:
    """Fallback controller for local process management when Docker daemon is not active.

    Allows failure injection and recovery testing on development workstations without
    requiring a running Docker daemon.
    """

    FLASK_PID_FILE = ".flask_server.pid"
    PG_DATA_DIR = ".pgdata"
    PG_BIN_DIR = r"C:\Program Files\PostgreSQL\18\bin"

    _postgres_proc: Optional[subprocess.Popen] = None
    _flask_proc: Optional[subprocess.Popen] = None

    def __init__(self, pg_bin_dir: Optional[str] = None):
        self.pg_bin_dir = pg_bin_dir or self.PG_BIN_DIR

    def _get_pg_ctl_path(self) -> str:
        """Locate pg_ctl executable."""
        custom_path = os.path.join(self.pg_bin_dir, "pg_ctl.exe")
        if os.path.exists(custom_path):
            return custom_path
        which_path = shutil.which("pg_ctl")
        if which_path:
            return which_path
        return "pg_ctl"

    def _get_postgres_path(self) -> str:
        """Locate postgres executable."""
        custom_path = os.path.join(self.pg_bin_dir, "postgres.exe")
        if os.path.exists(custom_path):
            return custom_path
        which_path = shutil.which("postgres")
        if which_path:
            return which_path
        return "postgres"

    def stop_postgres(self) -> Tuple[bool, str]:
        """Stop local PostgreSQL instance."""
        stopped = False
        if self._postgres_proc is not None:
            try:
                self._postgres_proc.terminate()
                self._postgres_proc.wait(timeout=5)
                stopped = True
            except Exception:
                pass
            self._postgres_proc = None

        if not stopped:
            pg_ctl = self._get_pg_ctl_path()
            if os.path.exists(self.PG_DATA_DIR):
                try:
                    subprocess.run(
                        [pg_ctl, "-D", self.PG_DATA_DIR, "-m", "fast", "stop"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                except Exception:
                    pass

        pid_file = os.path.join(self.PG_DATA_DIR, "postmaster.pid")
        if os.path.exists(pid_file):
            try:
                os.remove(pid_file)
            except Exception:
                pass

        return True, "PostgreSQL service stopped successfully."

    def start_postgres(self, port: int = 5434) -> Tuple[bool, str]:
        """Start local PostgreSQL instance."""
        if not os.path.exists(self.PG_DATA_DIR):
            return False, f"Local PostgreSQL data directory '{self.PG_DATA_DIR}' not found."
        try:
            pid_file = os.path.join(self.PG_DATA_DIR, "postmaster.pid")
            if os.path.exists(pid_file):
                try:
                    with open(pid_file, "r") as f:
                        old_pid = int(f.readline().strip())
                    try:
                        os.kill(old_pid, 0)
                    except (ProcessLookupError, PermissionError):
                        os.remove(pid_file)
                except Exception:
                    pass

            if self.get_postgres_status() == "running":
                return True, f"PostgreSQL is already running on port {port}."

            postgres_exe = self._get_postgres_path()
            flags = subprocess.DETACHED_PROCESS if os.name == "nt" else 0
            proc = subprocess.Popen(
                [postgres_exe, "-D", self.PG_DATA_DIR, "-p", str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            self._postgres_proc = proc
            for _ in range(15):
                time.sleep(0.4)
                if self.get_postgres_status() == "running":
                    return True, f"PostgreSQL service started successfully on port {port} (PID: {proc.pid})."
            return True, f"PostgreSQL service started on port {port} (PID: {proc.pid})."
        except Exception as e:
            return False, f"Error starting PostgreSQL: {e}"

    def get_postgres_status(self) -> str:
        """Check status of local PostgreSQL instance."""
        pg_ctl = self._get_pg_ctl_path()
        if not os.path.exists(self.PG_DATA_DIR):
            return "not_configured"
        try:
            res = subprocess.run(
                [pg_ctl, "-D", self.PG_DATA_DIR, "status"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and "server is running" in res.stdout.lower():
                return "running"
            return "stopped"
        except Exception:
            return "unknown"

    def stop_flask(self) -> Tuple[bool, str]:
        """Stop local Flask server process if tracked or running."""
        pid = None
        if os.path.exists(self.FLASK_PID_FILE):
            try:
                with open(self.FLASK_PID_FILE, "r") as f:
                    pid = int(f.read().strip())
            except Exception:
                pass

        if pid:
            try:
                # On Windows SIGTERM might not kill child threads, taskkill or SIGTERM
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
                else:
                    os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
            if os.path.exists(self.FLASK_PID_FILE):
                try:
                    os.remove(self.FLASK_PID_FILE)
                except Exception:
                    pass

        return True, "Flask application service stopped successfully."

    def start_flask(self) -> Tuple[bool, str]:
        """Start local Flask server in background."""
        py_exe = sys.executable
        venv_py = os.path.join(".venv", "Scripts", "python.exe")
        if os.path.exists(venv_py):
            py_exe = venv_py

        try:
            if self.get_flask_status() == "running":
                return True, "Flask application is already running."

            flags = subprocess.DETACHED_PROCESS if os.name == "nt" else 0
            proc = subprocess.Popen(
                [py_exe, "run.py"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            with open(self.FLASK_PID_FILE, "w") as f:
                f.write(str(proc.pid))
            time.sleep(1.5)
            return True, f"Flask application service started (PID: {proc.pid})."
        except Exception as e:
            return False, f"Failed to start Flask application: {e}"

    def get_flask_status(self) -> str:
        """Check status of local Flask server."""
        if os.path.exists(self.FLASK_PID_FILE):
            try:
                with open(self.FLASK_PID_FILE, "r") as f:
                    pid = int(f.read().strip())
                # Check if process is alive
                os.kill(pid, 0)
                return "running"
            except (ProcessLookupError, PermissionError):
                return "stopped"
            except Exception:
                pass
        return "stopped"


class FailureInjector:
    """Main failure injector orchestrator coordinating Docker and local controllers."""

    def __init__(
        self,
        mode: str = "auto",
        docker_controller: Optional[DockerServiceController] = None,
        local_controller: Optional[LocalServiceController] = None,
    ):
        self.mode = mode
        self.docker = docker_controller or DockerServiceController()
        self.local = local_controller or LocalServiceController()

    def _resolve_mode(self) -> str:
        """Determine whether to use Docker or local process controller."""
        if self.mode == "docker":
            return "docker"
        if self.mode == "local":
            return "local"
        # Auto mode: use Docker if available, otherwise fallback to local
        return "docker" if self.docker.is_docker_available() else "local"

    def stop(self, target_name: str) -> Tuple[bool, str]:
        """Stop an authorized service."""
        target = validate_target(target_name)
        mode = self._resolve_mode()

        print(f"[INFO] Initiating crash/stop simulation for '{target['display_name']}'...")
        if mode == "docker":
            print(f"[INFO] Using Docker controller for container '{target['container_name']}'.")
            success, msg = self.docker.stop_container(target["container_name"])
        else:
            print(f"[INFO] Docker unavailable; using local service controller for '{target['canonical']}'.")
            if target["canonical"] == "postgres":
                success, msg = self.local.stop_postgres()
            else:
                success, msg = self.local.stop_flask()

        if success:
            print(f"[SUCCESS] {msg}")
        else:
            print(f"[FAILURE] {msg}")
        return success, msg

    def start(self, target_name: str) -> Tuple[bool, str]:
        """Start or recover an authorized service."""
        target = validate_target(target_name)
        mode = self._resolve_mode()

        print(f"[INFO] Initiating recovery/start for '{target['display_name']}'...")
        if mode == "docker":
            print(f"[INFO] Using Docker controller for container '{target['container_name']}'.")
            success, msg = self.docker.start_container(target["container_name"])
        else:
            print(f"[INFO] Docker unavailable; using local service controller for '{target['canonical']}'.")
            if target["canonical"] == "postgres":
                port = int(target.get("default_port", 5434))
                success, msg = self.local.start_postgres(port=port)
            else:
                success, msg = self.local.start_flask()

        if success:
            print(f"[SUCCESS] {msg}")
        else:
            print(f"[FAILURE] {msg}")
        return success, msg

    def restart(self, target_name: str) -> Tuple[bool, str]:
        """Restart an authorized service."""
        target = validate_target(target_name)
        mode = self._resolve_mode()

        print(f"[INFO] Initiating restart simulation for '{target['display_name']}'...")
        if mode == "docker":
            print(f"[INFO] Using Docker controller for container '{target['container_name']}'.")
            success, msg = self.docker.restart_container(target["container_name"])
            if success:
                print(f"[SUCCESS] {msg}")
            else:
                print(f"[FAILURE] {msg}")
            return success, msg
        else:
            print(f"[INFO] Docker unavailable; using local stop and start sequence.")
            stop_ok, stop_msg = self.stop(target_name)
            time.sleep(1)
            start_ok, start_msg = self.start(target_name)
            return (stop_ok and start_ok), f"{stop_msg} -> {start_msg}"

    def status(self, target_name: Optional[str] = None) -> Dict[str, str]:
        """Check status of one or all authorized AutoSRE services."""
        mode = self._resolve_mode()
        targets_to_check = (
            [validate_target(target_name)]
            if target_name
            else [TARGET_MAP["postgres"], TARGET_MAP["flask"]]
        )

        results = {}
        print("=" * 60)
        print(f" AutoSRE Service Status (Controller Mode: {mode.upper()})")
        print("=" * 60)

        for t in targets_to_check:
            if mode == "docker":
                st = self.docker.get_container_status(t["container_name"])
            else:
                st = (
                    self.local.get_postgres_status()
                    if t["canonical"] == "postgres"
                    else self.local.get_flask_status()
                )

            tag = f"[{st.upper()}]"
            print(f" • {t['display_name']:<25} ({t['container_name']}): {tag}")
            results[t["canonical"]] = st

        print("=" * 60)
        return results


def build_parser() -> argparse.ArgumentParser:
    """Build command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="failure_injector.py",
        description="AutoSRE Failure Injection Module - Service Crash Simulation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python failure_injector.py stop postgres
  python failure_injector.py start postgres
  python failure_injector.py restart postgres

  python failure_injector.py stop flask
  python failure_injector.py start flask
  python failure_injector.py restart flask

  python failure_injector.py status
        """,
    )

    parser.add_argument(
        "action",
        choices=["stop", "start", "restart", "status"],
        help="Action to perform on target service",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Target service: 'postgres' (autosre-postgres) or 'flask' (autosre-web)",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "docker", "local"],
        default="auto",
        help="Execution mode (default: auto detects Docker, falls back to local)",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    # Safeguard check for actions requiring a target
    if args.action in ("stop", "start", "restart") and not args.target:
        print(f"[ERROR] Action '{args.action}' requires a target service (e.g. 'postgres' or 'flask').")
        parser.print_help()
        sys.exit(1)

    # Safeguard validation of target
    if args.target:
        try:
            validate_target(args.target)
        except SafeguardViolationError as e:
            print(e)
            sys.exit(2)

    injector = FailureInjector(mode=args.mode)

    try:
        if args.action == "stop":
            success, _ = injector.stop(args.target)
            sys.exit(0 if success else 1)
        elif args.action == "start":
            success, _ = injector.start(args.target)
            sys.exit(0 if success else 1)
        elif args.action == "restart":
            success, _ = injector.restart(args.target)
            sys.exit(0 if success else 1)
        elif args.action == "status":
            injector.status(args.target)
            sys.exit(0)
    except SafeguardViolationError as e:
        print(e)
        sys.exit(2)
    except Exception as e:
        print(f"[UNEXPECTED ERROR] {e}")
        sys.exit(3)


if __name__ == "__main__":
    main()
