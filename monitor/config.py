"""Configuration for the AutoSRE Health Monitoring Subsystem."""
import os
import platform
from dataclasses import dataclass, field
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()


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
    db_port: int = field(default_factory=lambda: int(os.getenv("DB_PORT", "5434")))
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
        if os.getenv("MONITOR_CHECK_INTERVAL"):
            try:
                config.check_interval = float(os.environ["MONITOR_CHECK_INTERVAL"])
            except ValueError:
                pass

        if os.getenv("MONITOR_LOG_FILE"):
            config.log_file = os.environ["MONITOR_LOG_FILE"]

        if os.getenv("MONITOR_INCIDENT_HISTORY_FILE"):
            config.incident_history_file = os.environ["MONITOR_INCIDENT_HISTORY_FILE"]

        if os.getenv("MONITOR_FLASK_URL"):
            config.flask_url = os.environ["MONITOR_FLASK_URL"]

        if os.getenv("MONITOR_CPU_THRESHOLD"):
            try:
                config.cpu_threshold = float(os.environ["MONITOR_CPU_THRESHOLD"])
            except ValueError:
                pass

        if os.getenv("MONITOR_MEMORY_THRESHOLD"):
            try:
                config.memory_threshold = float(os.environ["MONITOR_MEMORY_THRESHOLD"])
            except ValueError:
                pass

        if os.getenv("MONITOR_DISK_THRESHOLD"):
            try:
                config.disk_threshold = float(os.environ["MONITOR_DISK_THRESHOLD"])
            except ValueError:
                pass

        return config
