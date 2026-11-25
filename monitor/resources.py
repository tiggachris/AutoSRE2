"""System resource monitoring module using psutil."""
from dataclasses import dataclass
from typing import Optional
import psutil
from monitor.config import MonitorConfig


@dataclass
class ResourceStatus:
    """Current system resource metrics and threshold warning flags."""
    cpu_percent: float
    cpu_warning: bool
    memory_percent: float
    memory_warning: bool
    memory_used_gb: float
    memory_total_gb: float
    disk_percent: float
    disk_warning: bool
    disk_used_gb: float
    disk_total_gb: float

    @property
    def has_warnings(self) -> bool:
        """True if any resource exceeds its configured warning threshold."""
        return self.cpu_warning or self.memory_warning or self.disk_warning


class SystemResourceMonitor:
    """Monitors CPU, RAM, and Disk metrics with threshold breach detection."""

    def __init__(self, config: Optional[MonitorConfig] = None):
        self.config = config or MonitorConfig()

    def check_resources(self) -> ResourceStatus:
        """Sample current CPU, RAM, and disk utilization."""
        # CPU
        cpu_pct = float(psutil.cpu_percent(interval=None))
        cpu_warn = cpu_pct >= self.config.cpu_threshold

        # Memory
        mem = psutil.virtual_memory()
        mem_pct = float(mem.percent)
        mem_warn = mem_pct >= self.config.memory_threshold
        mem_used_gb = round(mem.used / (1024 ** 3), 2)
        mem_total_gb = round(mem.total / (1024 ** 3), 2)

        # Disk
        try:
            disk = psutil.disk_usage(self.config.disk_path)
            disk_pct = float(disk.percent)
            disk_used_gb = round(disk.used / (1024 ** 3), 2)
            disk_total_gb = round(disk.total / (1024 ** 3), 2)
        except Exception:
            # Fallback if disk path inaccessible
            disk_pct = 0.0
            disk_used_gb = 0.0
            disk_total_gb = 0.0

        disk_warn = disk_pct >= self.config.disk_threshold

        return ResourceStatus(
            cpu_percent=cpu_pct,
            cpu_warning=cpu_warn,
            memory_percent=mem_pct,
            memory_warning=mem_warn,
            memory_used_gb=mem_used_gb,
            memory_total_gb=mem_total_gb,
            disk_percent=disk_pct,
            disk_warning=disk_warn,
            disk_used_gb=disk_used_gb,
            disk_total_gb=disk_total_gb,
        )
