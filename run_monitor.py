"""CLI entry point for running the AutoSRE Health Monitoring Subsystem."""
import argparse
import sys
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.summary import format_summary


def parse_args():
    parser = argparse.ArgumentParser(
        description="AutoSRE Health Monitoring Subsystem v0.2",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=10.0,
        help="Check interval in seconds",
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=None,
        help="Maximum check cycles to run (None runs continuously)",
    )
    parser.add_argument(
        "--single-run",
        action="store_true",
        help="Execute a single health check cycle, print summary, and exit",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default="logs/monitor.log",
        help="Path to dedicated monitoring event log file",
    )
    parser.add_argument(
        "--incident-history-file",
        type=str,
        default="logs/incident_history.json",
        help="Path to structured JSON incident history file",
    )
    parser.add_argument(
        "--flask-url",
        type=str,
        default=None,
        help="Flask health endpoint URL (default: http://localhost:5000/health)",
    )
    parser.add_argument(
        "--db-port",
        type=int,
        default=None,
        help="PostgreSQL port (default from .env or 5434)",
    )
    parser.add_argument(
        "--cpu-threshold",
        type=float,
        default=80.0,
        help="CPU warning threshold percentage",
    )
    parser.add_argument(
        "--memory-threshold",
        type=float,
        default=85.0,
        help="Memory warning threshold percentage",
    )
    parser.add_argument(
        "--disk-threshold",
        type=float,
        default=90.0,
        help="Disk warning threshold percentage",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    config = MonitorConfig.from_env()
    config.check_interval = args.interval
    config.log_file = args.log_file
    config.incident_history_file = args.incident_history_file
    config.cpu_threshold = args.cpu_threshold
    config.memory_threshold = args.memory_threshold
    config.disk_threshold = args.disk_threshold

    if args.flask_url:
        config.flask_url = args.flask_url
    if args.db_port:
        config.db_port = args.db_port

    engine = MonitoringEngine(config=config)

    if args.single_run:
        report = engine.run_once()
        print(format_summary(report))
        sys.exit(0)

    engine.run_loop(
        interval=config.check_interval,
        max_iterations=args.iterations,
        print_summary=True,
    )


if __name__ == "__main__":
    main()
