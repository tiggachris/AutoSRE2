"""CLI entry point for running the AutoSRE Health Monitoring Subsystem."""
import argparse
import math
import sys
from typing import Callable, Optional, Sequence, TypeVar
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.summary import format_summary

_T = TypeVar("_T", int, float)


def _bounded_number(
    caster: Callable[[str], _T],
    min_val: float,
    max_val: Optional[float] = None,
    strict_min: bool = False,
    label: str = "value",
) -> Callable[[str], _T]:
    """Build an argparse type validator enforcing finite numeric bounds."""
    def _validator(raw: str) -> _T:
        try:
            value = caster(raw)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid {caster.__name__} value: '{raw}'") from exc
        if isinstance(value, float) and not math.isfinite(value):
            raise argparse.ArgumentTypeError(f"{label} must be finite")
        if value <= min_val if strict_min else value < min_val:
            op = ">" if strict_min else ">="
            raise argparse.ArgumentTypeError(f"{label} must be {op} {min_val}")
        if max_val is not None and value > max_val:
            raise argparse.ArgumentTypeError(f"{label} must be <= {max_val}")
        return value
    return _validator


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments while leaving unset env-backed flags as None."""
    parser = argparse.ArgumentParser(
        description="AutoSRE Health Monitoring Subsystem v0.2",
    )
    parser.add_argument(
        "--interval",
        type=_bounded_number(float, 0.0, strict_min=True, label="interval"),
        default=None,
        help="Check interval in seconds (default from env or 10.0)",
    )
    parser.add_argument(
        "--iterations",
        type=_bounded_number(int, 1, label="iterations"),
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
        default=None,
        help="Path to dedicated monitoring event log file (default from env or logs/monitor.log)",
    )
    parser.add_argument(
        "--incident-history-file",
        type=str,
        default=None,
        help="Path to structured JSON incident history file (default from env or logs/incident_history.json)",
    )
    parser.add_argument(
        "--flask-url",
        type=str,
        default=None,
        help="Flask health endpoint URL (default from env or http://localhost:5000/health)",
    )
    parser.add_argument(
        "--db-port",
        type=_bounded_number(int, 1, 65535, label="port"),
        default=None,
        help="PostgreSQL port (default from env or 5434)",
    )
    parser.add_argument(
        "--cpu-threshold",
        type=_bounded_number(float, 0.0, 100.0, label="percentage"),
        default=None,
        help="CPU warning threshold percentage (default from env or 80.0)",
    )
    parser.add_argument(
        "--memory-threshold",
        type=_bounded_number(float, 0.0, 100.0, label="percentage"),
        default=None,
        help="Memory warning threshold percentage (default from env or 85.0)",
    )
    parser.add_argument(
        "--disk-threshold",
        type=_bounded_number(float, 0.0, 100.0, label="percentage"),
        default=None,
        help="Disk warning threshold percentage (default from env or 90.0)",
    )
    return parser.parse_args(argv)


def build_config(args: argparse.Namespace) -> MonitorConfig:
    """Build MonitorConfig from environment variables with explicit CLI overrides."""
    config = MonitorConfig.from_env()
    overrides = (
        ("interval", "check_interval"),
        ("log_file", "log_file"),
        ("incident_history_file", "incident_history_file"),
        ("flask_url", "flask_url"),
        ("db_port", "db_port"),
        ("cpu_threshold", "cpu_threshold"),
        ("memory_threshold", "memory_threshold"),
        ("disk_threshold", "disk_threshold"),
    )
    for arg_name, config_attr in overrides:
        value = getattr(args, arg_name, None)
        if value is not None:
            setattr(config, config_attr, value)
    return config


def main():
    args = parse_args()
    config = build_config(args)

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
