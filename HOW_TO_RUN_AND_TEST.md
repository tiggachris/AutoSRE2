# ARES (AutoSRE) – Simple Step-by-Step Guide to Run, Test & Demo Everything

This guide lists the exact commands to test **every day's requirements** in order, written in plain steps so anyone (or an AI assistant) can verify and demonstrate the whole project end to end.

> **Maintenance Rule (Update After Every Day's Work):**
> After finishing each new day's work (Day 5, Day 6, etc.), **always update both [`HOW_TO_RUN_AND_TEST.md`](HOW_TO_RUN_AND_TEST.md) and [`README.md`](README.md)** with the new feature summary, test commands, and verification steps before wrapping up.

---

## Before You Start (30-Second Setup)

1. Open **PowerShell** in the project root folder:
   ```powershell
   cd c:\Users\Pranav\Desktop\University\Project\smth\AutoSRE
   ```
2. Always use the project's virtual environment Python (`.venv\Scripts\python.exe`) so all dependencies (`flask`, `psycopg2`, `psutil`, `pytest`, `requests`) are available.
3. **Important Note on Docker vs. Local Mode:**
   - If **Docker Desktop** is running, `docker compose up -d --build` runs everything in containers (`ares-web` and `ares-postgres`), and `failure_injector.py` controls those Docker containers.
   - If **Docker is not installed or stopped** (default local Windows setup), `failure_injector.py` automatically switches to **LOCAL mode** and starts/stops local PostgreSQL (`.pgdata` on port `5434`) and local Flask (`run.py` on port `5000`).

---

## Step 1: Check Day 1 – Infrastructure Setup (Flask + PostgreSQL + DB Connection)

**Goal:** Prove that the Flask web app starts, PostgreSQL starts, and Flask can talk to PostgreSQL.

1. Start PostgreSQL and wait 3 seconds for it to be ready:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 3
   ```
2. Start Flask in a **second terminal** (or background):
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
3. In your first terminal, check that Flask and the database are alive:
   ```powershell
   .venv\Scripts\python.exe -c "import requests; print(requests.get('http://127.0.0.1:5000/health').json())"
   ```
   **Expected:** Status `200` and `"status": "healthy"` with `"database": "connected"`.
4. Run the Day 1 live database integration test:
   ```powershell
   .venv\Scripts\pytest -v tests/integration/test_db_live.py tests/integration/test_routes.py
   ```
   **Expected:** All tests **PASS** (make sure you stopped the manual `run.py` if testing ports, though `test_routes.py` uses Flask's test client).

---

## Step 2: Check Day 2.1 – Health Monitoring Subsystem

**Goal:** Prove the monitor checks Flask, PostgreSQL, Docker container status, and CPU/RAM/Disk usage, detects failures & recoveries, and writes `logs/monitor.log`.

1. Make sure PostgreSQL is running (and wait 3 seconds):
   ```powershell
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 3
   ```
2. Run the automated 6-step Monitoring Demo:
   ```powershell
   .venv\Scripts\python.exe demo_monitoring.py
   ```
   **Expected:** Prints `ALL 6 VERIFICATION CHECKS PASSED SUCCESSFULLY!` and writes `logs/demo_monitor.log`.
3. Run a single CLI health snapshot (just like a human operator checking status):
   ```powershell
   .venv\Scripts\python.exe run_monitor.py --single-run
   ```
   **Expected:** Terminal dashboard prints service health (`flask_app`, `postgresql`), container checks, CPU/RAM/Disk percentages, and event counts.
4. Run the Day 2.1 unit & CLI tests:
   ```powershell
   .venv\Scripts\pytest -v tests/unit/test_monitor_config.py tests/unit/test_monitor_docker.py tests/unit/test_monitor_engine.py tests/unit/test_monitor_events.py tests/unit/test_monitor_health.py tests/unit/test_monitor_resources.py tests/unit/test_monitor_summary.py tests/unit/test_run_monitor.py tests/integration/test_run_monitor_cli.py
   ```

---

## Step 3: Check Day 2.2 – Failure Injection Module

**Goal:** Prove you can intentionally crash and restart PostgreSQL & Flask, while blocking unrelated services.

1. Check service status:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py status
   ```
2. Test PostgreSQL crash & recovery:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py stop postgres
   .venv\Scripts\python.exe failure_injector.py status postgres
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 3
   ```
3. Test Flask crash & recovery:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py start flask
   .venv\Scripts\python.exe failure_injector.py status flask
   .venv\Scripts\python.exe failure_injector.py stop flask
   ```
4. Test the safeguard (must block unknown targets):
   ```powershell
   .venv\Scripts\python.exe failure_injector.py stop redis
   ```
   **Expected:** Prints `[SAFEGUARD BLOCKED] Target 'redis' is NOT an authorized ARES service.` and exits without touching anything.
5. Run the automated Failure Injection unit tests and end-to-end script:
   ```powershell
   .venv\Scripts\pytest -v tests/unit/test_failure_injector.py
   .venv\Scripts\python.exe demo_failure_injection.py
   ```
   *(Note: If running `demo_failure_injection.py` inside a restricted Windows sandbox, `stop flask` via `taskkill` can sometimes hang—run it in a normal PowerShell window or run steps 1–4 manually.)*

---

## Step 4: Check Day 3 – Incident History Logging

**Goal:** Prove failures and recoveries are saved as structured JSON without duplicate entries across repeated monitor cycles.

1. Run the live Incident History verification script:
   ```powershell
   .venv\Scripts\python.exe verify_incident_history.py
   ```
   **What it does automatically:**
   - Starts PostgreSQL and verifies initial healthy state.
   - Stops PostgreSQL -> checks that `postgresql` `SERVICE_DOWN` (`CRITICAL`) is saved.
   - Runs a repeat check while down -> confirms no duplicate entry is added.
   - Starts PostgreSQL -> checks that `postgresql` `SERVICE_RECOVERED` (`INFO`) is saved.
   - Prints all JSON records and stops PostgreSQL cleanly.
2. Inspect the generated JSON file:
   ```powershell
   Get-Content logs\test_incident_history.json
   ```
3. Run the Incident History unit tests:
   ```powershell
   .venv\Scripts\pytest -v tests/unit/test_incident_history.py
   ```

---

## Step 5: Check Day 4 – Web Dashboard & Live APIs

**Goal:** Prove the dark-mode web dashboard UI and all `/api/*` endpoints work live.

1. Start PostgreSQL and wait 3 seconds:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 3
   ```
2. Start the Flask Dashboard server (leave this running in its terminal):
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
3. Open the dashboard in your web browser:
   **http://127.0.0.1:5000/**
   *(Check that the KPI strip, CPU/RAM/Disk meters, Flask & PostgreSQL status badges, chart, and incident history table load properly. Click **Run Live Probe** in the UI to test `/api/check`.)*
4. Optionally test the JSON API endpoints from another terminal:
   ```powershell
   .venv\Scripts\python.exe -c "import requests; print('OVERVIEW:', requests.get('http://127.0.0.1:5000/api/overview').status_code); print('CHECK:', requests.post('http://127.0.0.1:5000/api/check').status_code); print('INCIDENTS:', requests.get('http://127.0.0.1:5000/api/incidents?limit=5').json()['count'])"
   ```
5. Run Dashboard unit & route tests:
   ```powershell
   .venv\Scripts\pytest -v tests/unit/test_dashboard.py tests/integration/test_routes.py
   ```

---

## Quick All-In-One Automated Test Command (`pytest`)

To run **every single unit and integration test** (104 tests total) in one command:

```powershell
.venv\Scripts\python.exe failure_injector.py start postgres; Start-Sleep -Seconds 3; .venv\Scripts\pytest -v; .venv\Scripts\python.exe failure_injector.py stop postgres
```

> **Troubleshooting Known Local Checks (if any fail):**
> - If `test_live_postgres_health_check` complains `'autosre_db' == 'ares_db'`, check `DB_NAME` in `.env` vs `.env.example` (older `.pgdata` databases use `autosre_db` while Day 4 defaults use `ares_db`).
> - If `test_event_logger_get_recent_events_non_positive_limit` fails, make sure `monitor/events.py` has `if limit <= 0: return []` in `get_recent_events` (check `git diff monitor/events.py`).

---

## Live 2-Terminal Presentation Demo (Show Everything Working Together)

Use this flow when demonstrating the whole system live to someone:

1. **Terminal 1 (Start App + Monitor):**
   ```powershell
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 3
   .venv\Scripts\python.exe failure_injector.py start flask
   .venv\Scripts\python.exe run_monitor.py --interval 5
   ```
2. **Browser:** Open **http://127.0.0.1:5000/** to view the live ARES Dashboard.
3. **Terminal 2 (Break & Fix Things While Watching Terminal 1 & Dashboard):**
   ```powershell
   # Break PostgreSQL -> watch Terminal 1 & Dashboard turn UNHEALTHY + log SERVICE_DOWN
   .venv\Scripts\python.exe failure_injector.py stop postgres
   Start-Sleep -Seconds 6

   # Fix PostgreSQL -> watch Terminal 1 & Dashboard recover + log SERVICE_RECOVERED
   .venv\Scripts\python.exe failure_injector.py start postgres
   Start-Sleep -Seconds 6

   # Test safeguard -> must block unauthorized container
   .venv\Scripts\python.exe failure_injector.py stop redis

   # View saved logs and JSON incident history
   Get-Content logs\monitor.log -Tail 10
   Get-Content logs\incident_history.json -Tail 25
   ```

---

## Clean Shutdown (Always Run When Finished)

1. Press `Ctrl + C` in any terminal running `run_monitor.py` or `run.py`.
2. Stop both services and confirm they are `[STOPPED]`:
   ```powershell
   .venv\Scripts\python.exe failure_injector.py stop flask
   .venv\Scripts\python.exe failure_injector.py stop postgres
   .venv\Scripts\python.exe failure_injector.py status
   ```
   **Expected:** Both `PostgreSQL Database` and `Flask Web Application` show `[STOPPED]`.
