"""Unit tests for run_monitor CLI argument precedence and validation."""
import os
from unittest import mock
import pytest
from run_monitor import build_config, parse_args


def test_build_config_preserves_env_when_cli_flags_omitted():
    """Verify omitted CLI flags do not overwrite MonitorConfig.from_env() values."""
    env = {
        "MONITOR_CHECK_INTERVAL": "4.5",
        "MONITOR_LOG_FILE": "custom/env_monitor.log",
        "MONITOR_INCIDENT_HISTORY_FILE": "custom/env_incidents.json",
        "MONITOR_FLASK_URL": "http://127.0.0.1:5050/health",
        "MONITOR_CPU_THRESHOLD": "72.5",
        "MONITOR_MEMORY_THRESHOLD": "78.0",
        "MONITOR_DISK_THRESHOLD": "88.0",
        "DB_PORT": "5439",
    }
    with mock.patch.dict(os.environ, env, clear=True):
        args = parse_args([])
        config = build_config(args)
        assert config.check_interval == 4.5
        assert config.log_file == "custom/env_monitor.log"
        assert config.incident_history_file == "custom/env_incidents.json"
        assert config.flask_url == "http://127.0.0.1:5050/health"
        assert config.cpu_threshold == 72.5
        assert config.memory_threshold == 78.0
        assert config.disk_threshold == 88.0
        assert config.db_port == 5439


def test_build_config_cli_overrides_env():
    """Verify explicit CLI flags take precedence over environment variables."""
    env = {
        "MONITOR_CHECK_INTERVAL": "4.5",
        "MONITOR_LOG_FILE": "custom/env_monitor.log",
        "MONITOR_INCIDENT_HISTORY_FILE": "custom/env_incidents.json",
        "MONITOR_FLASK_URL": "http://127.0.0.1:5050/health",
        "MONITOR_CPU_THRESHOLD": "72.5",
        "MONITOR_MEMORY_THRESHOLD": "78.0",
        "MONITOR_DISK_THRESHOLD": "88.0",
        "DB_PORT": "5439",
    }
    with mock.patch.dict(os.environ, env, clear=True):
        args = parse_args([
            "--interval", "2.5",
            "--log-file", "cli/monitor.log",
            "--incident-history-file", "cli/incidents.json",
            "--flask-url", "http://127.0.0.1:9000/health",
            "--db-port", "5440",
            "--cpu-threshold", "60",
            "--memory-threshold", "65",
            "--disk-threshold", "70",
        ])
        config = build_config(args)
        assert config.check_interval == 2.5
        assert config.log_file == "cli/monitor.log"
        assert config.incident_history_file == "cli/incidents.json"
        assert config.flask_url == "http://127.0.0.1:9000/health"
        assert config.db_port == 5440
        assert config.cpu_threshold == 60.0
        assert config.memory_threshold == 65.0
        assert config.disk_threshold == 70.0


def test_build_config_defaults_without_env_or_cli():
    """Verify standard MonitorConfig defaults apply when neither env nor CLI flags are set."""
    with mock.patch.dict(os.environ, {}, clear=True):
        args = parse_args([])
        config = build_config(args)
        assert config.check_interval == 10.0
        assert config.log_file == "logs/monitor.log"
        assert config.incident_history_file == "logs/incident_history.json"
        assert config.flask_url == "http://localhost:5000/health"
        assert config.db_port == 5434
        assert config.cpu_threshold == 80.0
        assert config.memory_threshold == 85.0
        assert config.disk_threshold == 90.0


def test_parse_args_accepts_boundary_thresholds_and_port():
    """Verify inclusive boundary values (0/100 thresholds and ports 1/65535) are valid."""
    args = parse_args([
        "--cpu-threshold", "0",
        "--memory-threshold", "100",
        "--disk-threshold", "100",
        "--db-port", "1",
        "--iterations", "1",
        "--interval", "0.1",
    ])
    assert args.cpu_threshold == 0.0
    assert args.memory_threshold == 100.0
    assert args.disk_threshold == 100.0
    assert args.db_port == 1
    assert args.iterations == 1
    assert args.interval == 0.1


@pytest.mark.parametrize(
    "cli_args",
    [
        ["--interval", "0"],
        ["--interval", "-5"],
        ["--interval", "nan"],
        ["--interval", "inf"],
        ["--iterations", "0"],
        ["--iterations", "-2"],
        ["--cpu-threshold", "-0.1"],
        ["--cpu-threshold", "100.1"],
        ["--cpu-threshold", "nan"],
        ["--memory-threshold", "-1"],
        ["--memory-threshold", "101"],
        ["--disk-threshold", "-10"],
        ["--disk-threshold", "120"],
        ["--db-port", "0"],
        ["--db-port", "65536"],
    ],
)
def test_parse_args_rejects_invalid_numeric_bounds(cli_args):
    """Verify out-of-range CLI numeric arguments exit with parser error code 2."""
    with pytest.raises(SystemExit) as exc_info:
        parse_args(cli_args)
    assert exc_info.value.code == 2
