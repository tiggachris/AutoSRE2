"""CLI entry point for the ARES Closed-Loop Diagnosis & Remediation Runner."""
import argparse
import sys
from agents.orchestrator import AutoHealOrchestrator, format_agent_cycle
from monitor.config import MonitorConfig
from monitor.summary import format_summary


def parse_args():
    """Parse CLI options for closed-loop monitoring, diagnosis, and remediation."""
    parser = argparse.ArgumentParser(
        description="ARES Rule-Based Diagnosis & Safe Remediation Agent Runner",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--single-run", action="store_true", help="Run one Monitor->Diagnose->Remediate cycle and exit")
    parser.add_argument("--interval", type=float, default=10.0, help="Loop interval in seconds")
    parser.add_argument("--iterations", type=int, default=None, help="Max cycles to run (None runs continuously)")
    parser.add_argument("--dry-run", action="store_true", help="Diagnose issues without executing service restarts")
    parser.add_argument("--max-retries", type=int, default=3, help="Max remediation retries per service before escalating")
    parser.add_argument("--cooldown", type=float, default=10.0, help="Cooldown in seconds between attempts per service")
    parser.add_argument("--log-file", type=str, default="logs/monitor.log", help="Path to monitoring event log")
    parser.add_argument(
        "--incident-history-file",
        type=str,
        default="logs/incident_history.json",
        help="Path to structured JSON incident history file",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    if args.interval <= 0:
        print("[ERROR] --interval must be > 0", file=sys.stderr)
        sys.exit(2)

    config = MonitorConfig.from_env()
    config.check_interval = args.interval
    config.log_file = args.log_file
    config.incident_history_file = args.incident_history_file

    orchestrator = AutoHealOrchestrator(
        config=config,
        dry_run=args.dry_run,
        max_retries=args.max_retries,
        cooldown_seconds=args.cooldown,
    )

    if args.single_run:
        result = orchestrator.run_once()
        print(format_summary(result.followup_report or result.report))
        print(format_agent_cycle(result))
        sys.exit(0)

    orchestrator.run_loop(interval=args.interval, max_iterations=args.iterations, print_output=True)


if __name__ == "__main__":
    main()
