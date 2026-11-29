"""Unit tests for monitoring configuration."""
import os
from unittest import mock
import pytest
from monitor.config import MonitorConfig


def test_monitor_config_defaults():
    """Verify default values for MonitorConfig."""
    with mock.patch.dict(os.environ, {}, clear=True):
        config = MonitorConfig()
        assert config.check_interval == 10.0
        assert config.log_file == "logs/monitor.log"
        assert config.flask_url == "http://localhost:5000/health"
        assert config.flask_timeout == 3.0
        assert config.cpu_threshold == 80.0
        assert config.memory_threshold == 85.0
        assert config.disk_threshold == 90.0
        assert "autosre-web" in config.containers
        assert "autosre-postgres" in config.containers


def test_monitor_config_from_env():
    """Verify environment variable overrides for MonitorConfig."""
    custom_env = {
        "MONITOR_CHECK_INTERVAL": "5.5",
        "MONITOR_LOG_FILE": "custom/test_monitor.log",
        "MONITOR_FLASK_URL": "http://127.0.0.1:8080/health",
        "MONITOR_CPU_THRESHOLD": "75.0",
        "MONITOR_MEMORY_THRESHOLD": "70.0",
        "MONITOR_DISK_THRESHOLD": "65.0",
    }
    with mock.patch.dict(os.environ, custom_env, clear=True):
        config = MonitorConfig.from_env()
        assert config.check_interval == 5.5
        assert config.log_file == "custom/test_monitor.log"
        assert config.flask_url == "http://127.0.0.1:8080/health"
        assert config.cpu_threshold == 75.0
        assert config.memory_threshold == 70.0
        assert config.disk_threshold == 65.0


def test_monitor_config_invalid_env_fallback():
    """Verify invalid numeric environment variables fallback gracefully."""
    invalid_env = {
        "MONITOR_CHECK_INTERVAL": "invalid",
        "MONITOR_CPU_THRESHOLD": "not-a-number",
        "MONITOR_MEMORY_THRESHOLD": "abc",
        "MONITOR_DISK_THRESHOLD": "xyz",
    }
    with mock.patch.dict(os.environ, invalid_env, clear=True):
        config = MonitorConfig.from_env()
        assert config.check_interval == 10.0
        assert config.cpu_threshold == 80.0
        assert config.memory_threshold == 85.0
        assert config.disk_threshold == 90.0


def test_monitor_config_db_port_from_env():
    """Verify valid DB_PORT environment variable overrides default port."""
    with mock.patch.dict(os.environ, {"DB_PORT": "5435"}, clear=True):
        config = MonitorConfig()
        assert config.db_port == 5435
        assert MonitorConfig.from_env().db_port == 5435


@pytest.mark.parametrize("raw_port", ["invalid", "", "0", "-1", "65536"])
def test_monitor_config_invalid_db_port_fallback(raw_port):
    """Verify invalid or out-of-range DB_PORT falls back safely to 5434."""
    with mock.patch.dict(os.environ, {"DB_PORT": raw_port}, clear=True):
        config = MonitorConfig()
        assert config.db_port == 5434
        assert MonitorConfig.from_env().db_port == 5434


def test_monitor_config_out_of_range_env_fallback():
    """Verify non-positive intervals and out-of-range thresholds fall back to defaults."""
    invalid_env = {
        "MONITOR_CHECK_INTERVAL": "0",
        "MONITOR_CPU_THRESHOLD": "-5",
        "MONITOR_MEMORY_THRESHOLD": "105",
        "MONITOR_DISK_THRESHOLD": "nan",
    }
    with mock.patch.dict(os.environ, invalid_env, clear=True):
        config = MonitorConfig.from_env()
        assert config.check_interval == 10.0
        assert config.cpu_threshold == 80.0
        assert config.memory_threshold == 85.0
        assert config.disk_threshold == 90.0
