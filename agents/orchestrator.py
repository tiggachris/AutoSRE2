"""Closed-loop Monitor -> Diagnose -> Remediate -> Verify orchestrator for ARES."""
import time
from dataclasses import dataclass
from typing import Optional
from agents.diagnosis import DiagnosisAgent, DiagnosisFinding
from agents.remediation import RemediationAgent, RemediationResult
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine
from monitor.summary import MonitoringReport, format_summary


@dataclass
class AutoHealCycleResult:
    """Result of one Monitor -> Diagnose -> Remediate cycle."""

    report: MonitoringReport
    diagnosis: DiagnosisFinding
    remediation: Optional[RemediationResult] = None
    followup_report: Optional[MonitoringReport] = None


def format_agent_cycle(result: AutoHealCycleResult) -> str:
    """Format a readable terminal block summarizing diagnosis and remediation output."""
    lines = [
        f"[DIAGNOSIS]  issue={result.diagnosis.issue_type} | severity={result.diagnosis.severity} "
        f"| root_cause={result.diagnosis.root_cause_service or 'none'} "
        f"| action={result.diagnosis.recommended_action}",
        f"             {result.diagnosis.summary}",
    ]
    if result.remediation is not None:
        rem = result.remediation
        status_tag = (
            "DRY-RUN"
            if rem.dry_run
            else ("RECOVERED" if rem.verified_healthy else ("ESCALATED" if rem.escalated else "UNRESOLVED"))
        )
        lines.append(
            f"[REMEDIATE]  status={status_tag} | executed={rem.executed} "
            f"| target={rem.target_service} | attempts={rem.attempts_used}"
        )
        lines.append(f"             {rem.message}")
    return "\n".join(lines)


class AutoHealOrchestrator:
    """Coordinates MonitoringEngine, DiagnosisAgent, and RemediationAgent in a closed loop."""

    def __init__(
        self,
        config: Optional[MonitorConfig] = None,
        engine: Optional[MonitoringEngine] = None,
        diagnosis_agent: Optional[DiagnosisAgent] = None,
        remediation_agent: Optional[RemediationAgent] = None,
        *,
        dry_run: bool = False,
        max_retries: int = 3,
        cooldown_seconds: float = 10.0,
    ):
        self.config = config or MonitorConfig.from_env()
        self.engine = engine or MonitoringEngine(config=self.config)
        self.diagnosis_agent = diagnosis_agent or DiagnosisAgent(
            incident_history=self.engine.incident_history,
            event_logger=self.engine.event_logger,
        )
        self.remediation_agent = remediation_agent or RemediationAgent(
            config=self.config,
            health_checker=self.engine.health_checker,
            event_logger=self.engine.event_logger,
            max_retries=max_retries,
            cooldown_seconds=cooldown_seconds,
            dry_run=dry_run,
        )

    def run_once(self) -> AutoHealCycleResult:
        """Execute one closed-loop Monitor -> Diagnose -> Remediate -> Verify cycle."""
        report = self.engine.run_once()
        finding = self.diagnosis_agent.diagnose(report)

        remediation_result: Optional[RemediationResult] = None
        followup_report: Optional[MonitoringReport] = None

        if finding.requires_remediation:
            remediation_result = self.remediation_agent.remediate(finding)
            if remediation_result.verified_healthy:
                followup_report = self.engine.run_once()

        return AutoHealCycleResult(
            report=report,
            diagnosis=finding,
            remediation=remediation_result,
            followup_report=followup_report,
        )

    def run_loop(
        self,
        interval: Optional[float] = None,
        max_iterations: Optional[int] = None,
        print_output: bool = True,
    ) -> None:
        """Continuously monitor, diagnose, and remediate incidents."""
        check_interval = interval or self.config.check_interval
        iteration = 0

        try:
            while True:
                iteration += 1
                result = self.run_once()
                if print_output:
                    print(format_summary(result.followup_report or result.report))
                    print(format_agent_cycle(result))
                    print()

                if max_iterations and iteration >= max_iterations:
                    break
                time.sleep(check_interval)
        except KeyboardInterrupt:
            if print_output:
                print("\nShutting down ARES Auto-Heal Orchestrator gracefully...")
