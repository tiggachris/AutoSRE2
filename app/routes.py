"""HTTP Route definitions for ARES."""
from collections import deque
from flask import Blueprint, current_app, jsonify, render_template, request
from app.config import Config
from app.dashboard import (
    DEFAULT_INCIDENT_HISTORY_FILE,
    collect_dashboard_snapshot,
    load_incidents,
    query_incidents,
    run_agents_cycle,
)
from app.db import check_db_health

bp = Blueprint("main", __name__)


def _get_probe_history() -> deque:
    """Return the per-app bounded rolling buffer of dashboard probe samples."""
    return current_app.config.setdefault("PROBE_HISTORY", deque(maxlen=24))


def _get_incident_file() -> str:
    """Resolve the active incident history file path from app config or default."""
    return current_app.config.get("INCIDENT_HISTORY_FILE", DEFAULT_INCIDENT_HISTORY_FILE)


@bp.route("/", methods=["GET"])
def index():
    """Render the ARES Service Health & Incident Dashboard."""
    app_config = current_app.config.get("APP_CONFIG") or Config()
    return render_template(
        "dashboard.html",
        version=current_app.config.get("VERSION", "0.1.0"),
        flask_env=app_config.FLASK_ENV,
        db_target=f"{app_config.DB_HOST}:{app_config.DB_PORT}/{app_config.DB_NAME}",
    ), 200


@bp.route("/health", methods=["GET"])
def health():
    """System health check endpoint validating service and database connectivity."""
    app_config = current_app.config.get("APP_CONFIG")
    db_health = check_db_health(app_config)

    is_healthy = db_health.get("status") == "healthy"
    status_code = 200 if is_healthy else 503

    payload = {
        "status": "healthy" if is_healthy else "unhealthy",
        "service": "ARES",
        "database": db_health,
    }
    return jsonify(payload), status_code


@bp.route("/api/overview", methods=["GET"])
def api_overview():
    """Return live dashboard snapshot of services, containers, host resources, and incidents."""
    app_config = current_app.config.get("APP_CONFIG")
    probe_history = _get_probe_history()
    snapshot = collect_dashboard_snapshot(
        app_config,
        version=current_app.config.get("VERSION", "0.1.0"),
        incident_file=_get_incident_file(),
        probe_history=probe_history,
        record_probe=len(probe_history) == 0,
    )
    return jsonify(snapshot), 200


@bp.route("/api/check", methods=["POST"])
def api_check():
    """Execute a live telemetry probe and append a new sample to session history."""
    app_config = current_app.config.get("APP_CONFIG")
    probe_history = _get_probe_history()
    snapshot = collect_dashboard_snapshot(
        app_config,
        version=current_app.config.get("VERSION", "0.1.0"),
        incident_file=_get_incident_file(),
        probe_history=probe_history,
        record_probe=True,
    )
    return jsonify(snapshot), 200


@bp.route("/api/agents/run", methods=["POST"])
def api_agents_run():
    """Run one Monitor -> Diagnose -> Remediate -> Verify cycle on demand."""
    app_config = current_app.config.get("APP_CONFIG")
    payload = request.get_json(silent=True) or {}
    raw_dry = request.args.get("dry_run")
    dry_run = (
        str(raw_dry).lower() in ("1", "true", "yes")
        if raw_dry is not None
        else bool(payload.get("dry_run", False))
    )
    result = run_agents_cycle(
        app_config,
        version=current_app.config.get("VERSION", "0.1.0"),
        incident_file=_get_incident_file(),
        probe_history=_get_probe_history(),
        dry_run=dry_run,
    )
    return jsonify(result), 200


@bp.route("/api/incidents", methods=["GET"])
def api_incidents():
    """Return filtered incident history records from persistent JSON logs."""
    raw_limit = request.args.get("limit")
    limit = None
    if raw_limit is not None and raw_limit != "":
        try:
            limit = int(raw_limit)
        except ValueError:
            return jsonify({"error": "Invalid limit parameter; must be an integer >= 0"}), 400
        if limit < 0:
            return jsonify({"error": "Invalid limit parameter; must be >= 0"}), 400

    incident_file = _get_incident_file()
    all_records = load_incidents(incident_file)
    filtered = query_incidents(
        incident_file,
        severity=request.args.get("severity"),
        service=request.args.get("service"),
        search=request.args.get("q"),
        limit=limit,
    )
    return jsonify({
        "total": len(all_records),
        "count": len(filtered),
        "incidents": filtered,
    }), 200
