"""Configuration for the AutoSRE Health Monitoring Subsystem."""
import math
import os
import platform
from dataclasses import dataclass, field
from typing import Callable, List, Optional, TypeVar
from dotenv import load_dotenv

load_dotenv()

_T = TypeVar("_T", int, float)


def _parse_numeric_env(
    env_var: str,
    default: _T,
    caster: Callable[[str], _T],
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
    strict_min: bool = False,
) -> _T:
    """Parse a bounded numeric environment variable, returning default on invalid input."""
    raw = os.getenv(env_var)
    if not raw:
        return default
    try:
        value = caster(raw)
    except ValueError:
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    if min_val is not None and (value <= min_val if strict_min else value < min_val):
        return default
    if max_val is not None and value > max_val:
        return default
    return value


@dataclass
class MonitorConfig:
    """Monitoring subsystem configuration with sensible defaults."""

    # Loop and timing
    check_interval: float = 10.0

    # Logging
    log_file: str = "logs/monitor.log"
    incident_history_file: str = "logs/incident_history.json"

    # Flask HTTP check
    flask_url: str = "http://localhost:5000/health"
    flask_timeout: float = 3.0

    # PostgreSQL check
    db_host: str = field(default_factory=lambda: os.getenv("DB_HOST", "localhost"))
    db_port: int = field(
        default_factory=lambda: _parse_numeric_env("DB_PORT", 5434, int, min_val=1, max_val=65535)
    )
    db_name: str = field(default_factory=lambda: os.getenv("DB_NAME", "autosre_db"))
    db_user: str = field(default_factory=lambda: os.getenv("DB_USER", "autosre_user"))
    db_password: str = field(default_factory=lambda: os.getenv("DB_PASSWORD", "autosre_password"))
    db_timeout: float = 3.0

    # Docker containers to monitor
    containers: List[str] = field(default_factory=lambda: ["autosre-web", "autosre-postgres"])

    # Resource warning thresholds (percentage)
    cpu_threshold: float = 80.0
    memory_threshold: float = 85.0
    disk_threshold: float = 90.0

    # Disk path to monitor
    disk_path: str = field(
        default_factory=lambda: "C:\\" if platform.system().lower() == "windows" else "/"
    )

    @classmethod
    def from_env(cls) -> "MonitorConfig":
        """Instantiate configuration overridden by environment variables."""
        config = cls()
        config.check_interval = _parse_numeric_env(
            "MONITOR_CHECK_INTERVAL", config.check_interval, float, min_val=0.0, strict_min=True
        )
        for env_name, attr_name in (
            ("MONITOR_CPU_THRESHOLD", "cpu_threshold"),
            ("MONITOR_MEMORY_THRESHOLD", "memory_threshold"),
            ("MONITOR_DISK_THRESHOLD", "disk_threshold"),
        ):
            setattr(
                config,
                attr_name,
                _parse_numeric_env(
                    env_name, getattr(config, attr_name), float, min_val=0.0, max_val=100.0
                ),
            )

        for env_name, attr_name in (
            ("MONITOR_LOG_FILE", "log_file"),
            ("MONITOR_INCIDENT_HISTORY_FILE", "incident_history_file"),
            ("MONITOR_FLASK_URL", "flask_url"),
        ):
            if val := os.getenv(env_name):
                setattr(config, attr_name, val)

        return config
