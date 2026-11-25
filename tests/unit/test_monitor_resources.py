"""Unit tests for SystemResourceMonitor."""
from unittest import mock
from monitor.config import MonitorConfig
from monitor.resources import ResourceStatus, SystemResourceMonitor


def test_check_resources_nominal():
    """Verify check_resources returns normal status when below thresholds."""
    config = MonitorConfig(cpu_threshold=80.0, memory_threshold=85.0, disk_threshold=90.0)
    monitor = SystemResourceMonitor(config)

    mock_mem = mock.MagicMock(percent=45.0, used=8 * (1024 ** 3), total=16 * (1024 ** 3))
    mock_disk = mock.MagicMock(percent=60.0, used=100 * (1024 ** 3), total=500 * (1024 ** 3))

    with mock.patch("psutil.cpu_percent", return_value=35.0), \
         mock.patch("psutil.virtual_memory", return_value=mock_mem), \
         mock.patch("psutil.disk_usage", return_value=mock_disk):

        status = monitor.check_resources()
        assert status.cpu_percent == 35.0
        assert status.cpu_warning is False
        assert status.memory_percent == 45.0
        assert status.memory_warning is False
        assert status.disk_percent == 60.0
        assert status.disk_warning is False
        assert status.has_warnings is False
        assert status.memory_used_gb == 8.0
        assert status.memory_total_gb == 16.0


def test_check_resources_threshold_breaches():
    """Verify check_resources flags warnings when exceeding thresholds."""
    config = MonitorConfig(cpu_threshold=80.0, memory_threshold=85.0, disk_threshold=90.0)
    monitor = SystemResourceMonitor(config)

    mock_mem = mock.MagicMock(percent=88.5, used=14 * (1024 ** 3), total=16 * (1024 ** 3))
    mock_disk = mock.MagicMock(percent=92.1, used=460 * (1024 ** 3), total=500 * (1024 ** 3))

    with mock.patch("psutil.cpu_percent", return_value=82.4), \
         mock.patch("psutil.virtual_memory", return_value=mock_mem), \
         mock.patch("psutil.disk_usage", return_value=mock_disk):

        status = monitor.check_resources()
        assert status.cpu_percent == 82.4
        assert status.cpu_warning is True
        assert status.memory_percent == 88.5
        assert status.memory_warning is True
        assert status.disk_percent == 92.1
        assert status.disk_warning is True
        assert status.has_warnings is True
