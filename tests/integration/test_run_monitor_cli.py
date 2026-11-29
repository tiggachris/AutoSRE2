"""Integration tests for run_monitor.py CLI execution."""
import os
import subprocess
import sys


def test_cli_single_run_respects_env_overrides(tmp_path):
    """Verify run_monitor.py --single-run honors env-configured log and history files."""
    env_log = tmp_path / "env_monitor.log"
    env_history = tmp_path / "env_incidents.json"

    env = os.environ.copy()
    env.update({
        "MONITOR_LOG_FILE": str(env_log),
        "MONITOR_INCIDENT_HISTORY_FILE": str(env_history),
        "MONITOR_CHECK_INTERVAL": "3.5",
        "MONITOR_CPU_THRESHOLD": "75.0",
    })

    result = subprocess.run(
        [
            sys.executable,
            "run_monitor.py",
            "--single-run",
            "--flask-url",
            "http://127.0.0.1:59998/health",
            "--db-port",
            "59999",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )

    assert result.returncode == 0, result.stderr
    assert "AutoSRE Health Monitoring Subsystem" in result.stdout
    assert env_log.exists()
    assert env_history.exists()


def test_cli_invalid_interval_exits_with_error():
    """Verify run_monitor.py exits non-zero when given invalid CLI arguments."""
    result = subprocess.run(
        [sys.executable, "run_monitor.py", "--interval", "-5", "--single-run"],
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 2
    assert result.stderr.strip() != ""
