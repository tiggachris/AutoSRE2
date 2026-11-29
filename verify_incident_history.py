import json
import os
import subprocess
import time
from monitor.config import MonitorConfig
from monitor.engine import MonitoringEngine

# Ensure PG is started first to have a clean initial healthy baseline
subprocess.run([r".venv\Scripts\python.exe", "failure_injector.py", "start", "postgres"], capture_output=True, text=True)
time.sleep(2)

test_json = "logs/test_incident_history.json"
test_log = "logs/test_monitor.log"
if os.path.exists(test_json):
    os.remove(test_json)
if os.path.exists(test_log):
    os.remove(test_log)

config = MonitorConfig(log_file=test_log, incident_history_file=test_json, db_port=5434)
engine = MonitoringEngine(config=config)

# 1. Baseline: healthy
r1 = engine.run_once()
print("Initial PG Healthy:", r1.services["postgresql"].healthy)

# 2. Stop PG via failure injector
stop_res = subprocess.run([r".venv\Scripts\python.exe", "failure_injector.py", "stop", "postgres"], capture_output=True, text=True)
print("Stop PG output:", stop_res.stdout.strip())
time.sleep(1)

# 3. Detect failure
r2 = engine.run_once()
print("Post-stop PG Healthy:", r2.services["postgresql"].healthy)

# 3b. Repeat check to ensure no duplicates
r2b = engine.run_once()

# 4. Restart PG via failure injector
start_res = subprocess.run([r".venv\Scripts\python.exe", "failure_injector.py", "start", "postgres"], capture_output=True, text=True)
print("Start PG output:", start_res.stdout.strip())
time.sleep(2)

# 5. Detect recovery
r3 = engine.run_once()
print("Post-recovery PG Healthy:", r3.services["postgresql"].healthy)

# 5b. Repeat check to ensure no duplicates
r3b = engine.run_once()

# Verify JSON contents
with open(test_json, "r", encoding="utf-8") as f:
    records = json.load(f)

print("--- INCIDENT HISTORY JSON RECORDS ---")
print(json.dumps(records, indent=2))

# Verify specific postgres records
pg_records = [r for r in records if r["affected_service"] == "postgresql"]
print(f"Total postgres records: {len(pg_records)}")
for r in pg_records:
    print(f"{r['timestamp']} - {r['affected_service']} - {r['event_type']} - {r['severity']} - {r['description']}")

# Cleanup: stop postgres
subprocess.run([r".venv\Scripts\python.exe", "failure_injector.py", "stop", "postgres"], capture_output=True, text=True)
print("Cleanup: PostgreSQL stopped successfully.")
