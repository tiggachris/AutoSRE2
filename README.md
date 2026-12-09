# ARES: A Multi-Agent AI System for Automated Incident Response in IT Infrastructure

ARES is a multi-agent AI system for automated incident response in IT infrastructure, designed to monitor, diagnose, remediate, and verify incidents across cloud and server applications.

---

## Day 1 – Infrastructure Setup
- **WSL**: Configured Linux-compatible development environment on Windows via WSL with Python 3.10+.
- **Flask**: Developed Flask 3.x REST application serving `/` (homepage) and `/health` (system health).
- **Docker**: Created container definition for production application packaging via Dockerfile.
- **Docker Compose**: Orchestrated multi-container architecture for web application and database services.
- **PostgreSQL**: Deployed PostgreSQL relational database storing application state and health metrics.
- **Database connectivity**: Implemented connection management, error handling, and latency probing.
- **Git/GitHub**: Established repository structure, version control workflow, and ignore rules.

---

## Day 2 – Submodule Development

### 2.1 Health Monitoring Subsystem
- **Service health checks**: Active HTTP polling of the Flask web service with latency measurement.
- **PostgreSQL connectivity monitoring**: Live SQL ping (`SELECT 1;`) and query latency monitoring.
- **Docker container monitoring**: Container state, exit code, and restart count tracking via Docker CLI.
- **CPU, RAM and disk metrics**: Host system resource sampling using the Python `psutil` library.
- **Failure and recovery detection**: State-transition engine tracking healthy, failing, and recovered states.
- **Monitoring event logs**: Dedicated log file (`logs/monitor.log`) with timestamps, severities, and deduplication.

### 2.2 Failure Injection Module
- **Service crash simulation**: Standalone CLI script (`failure_injector.py`) for injecting service faults.
- **Flask container stop/restart**: Commands to stop, start, and restart the `ares-web` container.
- **PostgreSQL container stop/restart**: Commands to stop, start, and restart the `ares-postgres` container.
- **Controlled failure testing**: Target safeguards and end-to-end integration tests verifying monitor detection.

---

## Day 3 – Incident History Logging
- **Structured JSON incident history**: Persistent machine-readable incident storage (`logs/incident_history.json`).
- **Persistent recording of failure and recovery events**: Automated logging of service outages and recovery transitions.
- **Timestamped incident records**: Granular ISO timestamping with affected service, event type, severity, and description.
- **Duplicate event prevention**: Transition-based filtering avoiding repeated records across monitoring cycles.
- **Integration with the Health Monitoring Subsystem**: Seamless hook into `EventLogger` and `MonitoringEngine`.
- **Support for Diagnosis Agent**: Foundation designed to supply structured historical incident context to future diagnosis modules.

---

## Day 4 – Web Dashboard & ARES Rebranding
- **Service Health & Incident Web Dashboard**: Interactive dark-mode UI served at `/` (`app/templates/dashboard.html`, `app/static/dashboard.css`, `app/static/dashboard.js`, `app/static/charts.js`).
- **Live Telemetry & Incident APIs**: Added `app/dashboard.py` and endpoints `/api/overview`, `/api/check` (on-demand live probe), and `/api/incidents` (filterable by severity, service, search query, and limit) in `app/routes.py`.
- **Real-Time Monitoring Visualizations**: Divided KPI strip, session probe SVG chart (`CPU %` and `PostgreSQL latency ms`), `psutil` CPU/RAM/disk meters, service/container table, and searchable incident history view.
- **ARES Rebranding & Config Alignment**: Renamed project titles, service identifiers (`ARES`), container targets (`ares-web`, `ares-postgres`), database defaults (`ares_db`, `ares_user`), CLI banners, and Docker configs to **ARES: A Multi-Agent AI System for Automated Incident Response in IT Infrastructure**.
- **Dashboard Test Coverage**: Added unit tests (`tests/unit/test_dashboard.py`) and route integration tests (`tests/integration/test_routes.py`) verifying telemetry aggregation, incident filtering, and API endpoints.

---

## Day 5 – Rule-Based Diagnosis & Safe Remediation Agents
- **Rule-based Diagnosis Agent**: Triage engine (`agents/diagnosis.py`) identifying root causes (`DATABASE_OUTAGE`, `CASCADING_APP_FAILURE`, `APP_OUTAGE`, `RESOURCE_PRESSURE`) while prioritizing PostgreSQL over cascading Flask `/health` `503` failures.
- **Playbook-based Remediation Agent**: Safe recovery executor (`agents/remediation.py`) supporting allowlisted `start_service` / `restart_service` actions on `ares-postgres` and `ares-web`.
- **Guardrails & closed-loop verification**: Cooldown timers, max-retry escalation, `--dry-run` support, and post-remediation health verification via `ServiceHealthChecker`.
- **Auto-heal orchestrator & CLI**: Closed-loop `Monitor -> Diagnose -> Remediate -> Verify` runner (`agents/orchestrator.py`, `run_agents.py`) logging audit events (`DIAGNOSIS_COMPLETED`, `REMEDIATION_*`) to `logs/monitor.log` and `logs/incident_history.json`.
- **Dashboard Agents panel & API**: Added the **Diagnosis & Remediation Agents** panel on `/` (`Dry-run triage` & `Run auto-heal` buttons) backed by live triage snapshots and `POST /api/agents/run`.
- **Agent verification & unit tests**: Added `demo_auto_heal.py` and unit suites (`test_diagnosis_agent.py`, `test_remediation_agent.py`, `test_auto_heal_orchestrator.py`).

---

## Future Development
ARES is an ongoing project. Additional modules, features, testing suites, and documentation will be added as development progresses:
- **LLM-Assisted Diagnosis (Planned)**: Deeper root-cause correlation across multi-service logs and historical incidents.
- **Expanded Remediation Playbooks (Planned)**: Resource mitigation playbooks and automated rollback actions.
- **Multi-Agent Orchestration (Planned)**: Collaborative SRE agent workflows and escalation policies.

> **Documentation Maintenance:** After completing each day's work, update both `README.md` (new Day section) and [`HOW_TO_RUN_AND_TEST.md`](HOW_TO_RUN_AND_TEST.md) (verification & demo commands).

---

## Project Structure

```
ARES/
├── agents/                       # Day 5: Diagnosis & Remediation Agents
│   ├── __init__.py               # Agent package exports
│   ├── diagnosis.py              # DiagnosisAgent (rule-based root-cause triage)
│   ├── orchestrator.py           # AutoHealOrchestrator (closed-loop runner)
│   └── remediation.py            # RemediationAgent (safe playbooks, guardrails, verify)
├── app/
│   ├── __init__.py               # Flask application factory
│   ├── config.py                 # Application configuration & environment loader
│   ├── dashboard.py              # Live dashboard telemetry collector & incident queries
│   ├── db.py                     # Database connection pool & health checks
│   ├── routes.py                 # Routes: /, /health, /api/overview, /api/check, /api/incidents, /api/agents/run
│   ├── static/                   # Dashboard CSS, JS, and SVG chart renderer
│   └── templates/                # Jinja2 HTML template (dashboard.html)
├── monitor/                      # Health Monitoring Subsystem (v0.2)
│   ├── __init__.py               # Monitoring package exports
│   ├── config.py                 # MonitorConfig (intervals, thresholds, endpoints)
│   ├── docker_monitor.py         # Docker container status & restart tracker
│   ├── engine.py                 # MonitoringEngine (lifecycle, transitions, deduplication)
│   ├── events.py                 # EventLogger, MonitoringEvent, Severity, EventType
│   ├── health.py                 # ServiceHealthChecker (HTTP & PostgreSQL probes)
│   ├── incident_history.py       # IncidentHistory & IncidentRecord (structured JSON logging)
│   ├── resources.py              # SystemResourceMonitor (CPU, RAM, Disk via psutil)
│   └── summary.py                # MonitoringReport & terminal dashboard formatter
├── tests/
│   ├── __init__.py
│   ├── conftest.py               # Shared pytest fixtures
│   ├── unit/                     # Unit test suites
│   │   ├── test_auto_heal_orchestrator.py # Closed-loop orchestrator tests
│   │   ├── test_config.py        # Application configuration tests
│   │   ├── test_dashboard.py     # Dashboard telemetry & incident query tests
│   │   ├── test_db.py            # Database utility tests
│   │   ├── test_diagnosis_agent.py # Rule-based diagnosis triage tests
│   │   ├── test_failure_injector.py # Failure injector & safeguard tests
│   │   ├── test_incident_history.py # Incident history logging tests
│   │   ├── test_monitor_config.py   # Monitor configuration tests
│   │   ├── test_monitor_docker.py   # Docker monitoring tests
│   │   ├── test_monitor_engine.py   # State transitions & deduplication tests
│   │   ├── test_monitor_events.py   # Event logger & counter tests
│   │   ├── test_monitor_health.py   # Service probe tests
│   │   ├── test_monitor_resources.py# Resource monitor & threshold tests
│   │   ├── test_monitor_summary.py  # Summary formatting tests
│   │   ├── test_remediation_agent.py # Playbook, guardrail & verify tests
│   │   └── test_run_monitor.py      # Monitor CLI precedence & validation tests
│   └── integration/              # Live integration test suites
│       ├── test_db_live.py       # Live PostgreSQL integration tests
│       ├── test_monitor_events_docker.py # Engine & Windows Docker error integration tests
│       ├── test_monitor_live.py  # Live monitor probe & transition tests
│       ├── test_routes.py        # Flask HTTP & dashboard endpoint tests
│       └── test_run_monitor_cli.py # Subprocess monitor CLI integration tests
├── failure_injector.py           # Failure Injection CLI (Service Crash Simulation)
├── run_agents.py                 # Closed-loop Diagnosis & Remediation CLI runner
├── run_monitor.py                # Health Monitoring CLI runner
├── run.py                        # Flask development server runner
├── demo_auto_heal.py             # Closed-loop diagnosis & remediation live demo
├── demo_monitoring.py            # Health monitor failure/recovery verification demo
├── demo_failure_injection.py     # End-to-end failure injection integration demo
├── Dockerfile                    # Production container image
├── docker-compose.yml            # Multi-container service orchestration
├── requirements.txt              # Production dependencies
├── requirements-dev.txt          # Development and testing dependencies
├── .env.example                  # Environment template
├── .gitignore
├── .dockerignore
├── HOW_TO_RUN_AND_TEST.md        # Step-by-step verification & demo commands per day
└── README.md
```

---

## Jira and GitHub Integration

### Jira Issue
- **Issue:** [AUTO-12 - Implement Incident History and Logging](https://bcah-team-r3jqjap7.atlassian.net/browse/AUTO-12)
- **Parent Epic:** AUTO-2 - Monitor and Incident Store
- **Sprint:** Sprint 1

### Implementation
- `monitor/incident_history.py` - Incident history module
- `tests/unit/test_incident_history.py` - Unit tests
- `verify_incident_history.py` - Verification script

### Git Integration
- **Repository:** https://github.com/tiggachris/AutoSRE2
- **Feature branch:** `test`
- **Jira-linked integration branch:** `AUTO-12-incident-history`
- **Implementation commit:** `18264a4` - Add incident logging feature
- **Integration commit:** `442e544` - AUTO-12 Integrate incident history implementation

The incident history implementation was developed and committed on the `test` branch, then integrated into the Jira-linked branch for traceability.

### Pull Request Evidence
- **Pull Request:** [AUTO-12: Implement Incident History and Logging](https://github.com/tiggachris/AutoSRE2/pull/2)
- **Status:** Merged into `main`
- Pull request creation, review, and merge evidence are documented through screenshots.

---

## Quickstart & Usage

### Prerequisites
- Python 3.10+
- Docker & Docker Compose
- Git

### 1. Run with Docker Compose
```bash
docker compose up --build
```
Access endpoints:
- Dashboard: `http://localhost:5000/`
- Health check: `http://localhost:5000/health`
- Overview API: `http://localhost:5000/api/overview`
- Incidents API: `http://localhost:5000/api/incidents`

### 2. Run Health Monitoring Subsystem
```bash
# Continuous monitoring loop (every 10 seconds by default)
python run_monitor.py

# Single check cycle with terminal summary output
python run_monitor.py --single-run

# Custom interval and thresholds
python run_monitor.py --interval 5.0 --cpu-threshold 75.0 --log-file logs/monitor.log
```

### 3. Run Failure Injection Module
```bash
# Inspect status of ARES services
python failure_injector.py status

# Stop / crash PostgreSQL container (ares-postgres)
python failure_injector.py stop postgres

# Restart / recover PostgreSQL container
python failure_injector.py start postgres

# Stop / crash Flask web application (ares-web)
python failure_injector.py stop flask

# Restart / recover Flask web application
python failure_injector.py start flask
```
*Safeguards automatically block requests targeting unauthorized containers (e.g. `python failure_injector.py stop redis`).*

### 4. Run Automated Demonstrations
```bash
# Health Monitor 6-step failure and recovery demonstration
python demo_monitoring.py

# Failure Injector 11-step end-to-end integration demonstration
python demo_failure_injection.py
```

### 5. Run Test Suite
```bash
# Run all unit and integration tests (56 tests)
pytest -v

# Run with full coverage report
pytest --cov=app --cov=monitor --cov=failure_injector --cov-report=term-missing tests/
```
