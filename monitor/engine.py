"""Orchestration engine for the AutoSRE health monitoring subsystem."""
import time
from datetime import datetime
from typing import Dict, Optional
from monitor.config import MonitorConfig
from monitor.docker_monitor import ContainerStatus, DockerMonitor
from monitor.events import EventLogger, EventType, MonitoringEvent, Severity
from monitor.health import ServiceHealthChecker, ServiceStatus
from monitor.incident_history import IncidentHistory
from monitor.resources import ResourceStatus, SystemResourceMonitor
from monitor.summary import MonitoringReport, format_summary


class MonitoringEngine:
    """Coordinates service checks, Docker monitoring, resource monitoring,

    event logging, and summary reporting.
    """

    def __init__(
        self,
        config: Optional[MonitorConfig] = None,
        health_checker: Optional[ServiceHealthChecker] = None,
        docker_monitor: Optional[DockerMonitor] = None,
        resource_monitor: Optional[SystemResourceMonitor] = None,
        event_logger: Optional[EventLogger] = None,
        incident_history: Optional[IncidentHistory] = None,
    ):
        self.config = config or MonitorConfig()
        self.health_checker = health_checker or ServiceHealthChecker(self.config)
        self.docker_monitor = docker_monitor or DockerMonitor(self.config)
        self.resource_monitor = resource_monitor or SystemResourceMonitor(self.config)
        
        self.incident_history = incident_history
        if self.incident_history is None and getattr(self.config, "incident_history_file", None):
            self.incident_history = IncidentHistory(self.config.incident_history_file)

        self.event_logger = event_logger or EventLogger(
            log_file=self.config.log_file,
            incident_history=self.incident_history,
        )

        # Session tracking
        self.start_time = time.time()
        self.iteration = 0

        # State transition tracking to avoid repeated unchanged alerts
        self._service_states: Dict[str, Optional[bool]] = {}
        self._container_states: Dict[str, Optional[str]] = {}
        self._container_restarts: Dict[str, int] = {}
        self._resource_warnings: Dict[str, bool] = {
            "cpu": False,
            "memory": False,
            "disk": False,
        }

    def _process_service_transitions(
        self, services: Dict[str, ServiceStatus]
    ) -> None:
        """Detect state changes (healthy <-> unhealthy) for each service."""
        for name, current in services.items():
            prev = self._service_states.get(name)

            if prev is None:
                # First check cycle
                self._service_states[name] = current.healthy
                if not current.healthy:
                    self.event_logger.log_event(
                        service=name,
                        event_type=EventType.SERVICE_DOWN,
                        severity=Severity.CRITICAL,
                        description=f"Service initially reported unhealthy: {current.error}",
                        details=current.details,
                    )
            elif prev is True and not current.healthy:
                # Transition: Healthy -> Unhealthy
                self._service_states[name] = False
                self.event_logger.log_event(
                    service=name,
                    event_type=EventType.SERVICE_DOWN,
                    severity=Severity.CRITICAL,
                    description=f"Service failed: {current.error}",
                    details=current.details,
                )
            elif prev is False and current.healthy:
                # Transition: Unhealthy -> Healthy (Recovery)
                self._service_states[name] = True
                lat_info = (
                    f" (latency: {current.latency_ms:.1f}ms)"
                    if current.latency_ms is not None
                    else ""
                )
                self.event_logger.log_event(
                    service=name,
                    event_type=EventType.SERVICE_RECOVERED,
                    severity=Severity.INFO,
                    description=f"Service recovered and responding normally{lat_info}",
                    details=current.details,
                )
            # If prev == current.healthy, do nothing (no duplicate unchanged logs)

    def _process_container_transitions(
        self, containers: Dict[str, ContainerStatus]
    ) -> None:
        """Detect status changes and restart count increases for Docker containers."""
        for name, current in containers.items():
            prev_status = self._container_states.get(name)
            prev_restarts = self._container_restarts.get(name, 0)

            if prev_status is None:
                # First check cycle
                self._container_states[name] = current.status
                self._container_restarts[name] = current.restart_count
                if current.status in ("exited", "dead"):
                    self.event_logger.log_event(
                        service=f"container:{name}",
                        event_type=EventType.CONTAINER_STOPPED,
                        severity=Severity.CRITICAL,
                        description=f"Container is stopped (exit code: {current.exit_code})",
                        details=current.details,
                    )
            else:
                # Check running state transition
                if prev_status == "running" and current.status != "running":
                    self.event_logger.log_event(
                        service=f"container:{name}",
                        event_type=EventType.CONTAINER_STOPPED,
                        severity=Severity.CRITICAL,
                        description=f"Container stopped or transitioned to status '{current.status}'",
                        details=current.details,
                    )
                elif prev_status != "running" and current.status == "running":
                    self.event_logger.log_event(
                        service=f"container:{name}",
                        event_type=EventType.CONTAINER_RECOVERED,
                        severity=Severity.INFO,
                        description=f"Container recovered and is now running",
                        details=current.details,
                    )

                # Check restart count increase
                if current.restart_count > prev_restarts:
                    self.event_logger.log_event(
                        service=f"container:{name}",
                        event_type=EventType.CONTAINER_RESTARTED,
                        severity=Severity.WARNING,
                        description=(
                            f"Container restarted (restart count increased "
                            f"from {prev_restarts} to {current.restart_count})"
                        ),
                        details=current.details,
                    )

                self._container_states[name] = current.status
                self._container_restarts[name] = current.restart_count

    def _process_resource_transitions(self, resources: ResourceStatus) -> None:
        """Detect threshold breaches and normalization for system resources."""
        checks = [
            (
                "cpu",
                resources.cpu_warning,
                f"CPU utilisation at {resources.cpu_percent:.1f}% exceeded threshold {self.config.cpu_threshold:.1f}%",
                f"CPU utilisation returned to normal at {resources.cpu_percent:.1f}%",
            ),
            (
                "memory",
                resources.memory_warning,
                f"RAM utilisation at {resources.memory_percent:.1f}% exceeded threshold {self.config.memory_threshold:.1f}%",
                f"RAM utilisation returned to normal at {resources.memory_percent:.1f}%",
            ),
            (
                "disk",
                resources.disk_warning,
                f"Disk utilisation at {resources.disk_percent:.1f}% exceeded threshold {self.config.disk_threshold:.1f}%",
                f"Disk utilisation returned to normal at {resources.disk_percent:.1f}%",
            ),
        ]

        for res_name, is_warning, warn_desc, norm_desc in checks:
            prev_warn = self._resource_warnings[res_name]
            if not prev_warn and is_warning:
                # Normal -> Warning
                self._resource_warnings[res_name] = True
                self.event_logger.log_event(
                    service=f"system:{res_name}",
                    event_type=EventType.RESOURCE_WARNING,
                    severity=Severity.WARNING,
                    description=warn_desc,
                )
            elif prev_warn and not is_warning:
                # Warning -> Normal (Recovery)
                self._resource_warnings[res_name] = False
                self.event_logger.log_event(
                    service=f"system:{res_name}",
                    event_type=EventType.RESOURCE_NORMAL,
                    severity=Severity.INFO,
                    description=norm_desc,
                )

    def run_once(self) -> MonitoringReport:
        """Execute a single monitoring check cycle across all targets."""
        self.iteration += 1
        uptime = time.time() - self.start_time

        # 1. Check services
        services = self.health_checker.check_all()
        self._process_service_transitions(services)

        # 2. Check Docker containers
        containers = self.docker_monitor.check_all()
        self._process_container_transitions(containers)

        # 3. Check system resources
        resources = self.resource_monitor.check_resources()
        self._process_resource_transitions(resources)

        report = MonitoringReport(
            timestamp=datetime.now(),
            iteration=self.iteration,
            uptime_seconds=uptime,
            services=services,
            containers=containers,
            resources=resources,
            total_failure_events=self.event_logger.total_failure_events,
            recent_events=self.event_logger.get_recent_events(limit=5),
        )
        return report

    def run_loop(
        self,
        interval: Optional[float] = None,
        max_iterations: Optional[int] = None,
        print_summary: bool = True,
    ) -> None:
        """Run continuous monitoring loop."""
        check_interval = interval or self.config.check_interval

        self.event_logger.log_event(
            service="autosre_monitor",
            event_type=EventType.MONITOR_LIFECYCLE,
            severity=Severity.INFO,
            description=f"Monitoring subsystem started (interval={check_interval}s)",
        )

        try:
            while True:
                report = self.run_once()
                if print_summary:
                    print(format_summary(report))
                    print()

                if max_iterations and self.iteration >= max_iterations:
                    break

                time.sleep(check_interval)
        except KeyboardInterrupt:
            print("\nShutting down AutoSRE Health Monitor gracefully...")
        finally:
            self.event_logger.log_event(
                service="autosre_monitor",
                event_type=EventType.MONITOR_LIFECYCLE,
                severity=Severity.INFO,
                description="Monitoring subsystem stopped",
            )
