"""
sql_tools.py
────────────
All SQL tool functions available to agents.
READ operations execute immediately.
WRITE operations return a proposal that requires human approval.
"""

import sqlite3
import json
import os
from datetime import datetime
from typing import Any

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "database", "app_management.db")


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _rows_to_list(rows) -> list[dict]:
    return [dict(row) for row in rows]


# ═══════════════════════════════════════════════════════════════════════════
# READ TOOLS — No approval needed
# ═══════════════════════════════════════════════════════════════════════════

def run_select_query(sql: str, params: list = None) -> str:
    """
    Execute a SELECT query and return results as JSON string.
    Only SELECT statements are allowed here.
    """
    sql = sql.strip()
    if not sql.upper().startswith("SELECT"):
        return json.dumps({"error": "Only SELECT queries allowed in run_select_query."})
    try:
        conn = _conn()
        cursor = conn.cursor()
        cursor.execute(sql, params or [])
        rows = _rows_to_list(cursor.fetchall())
        conn.close()
        return json.dumps({"success": True, "row_count": len(rows), "rows": rows}, default=str)
    except Exception as e:
        return json.dumps({"error": str(e)})


def get_incident(inc_id: str) -> str:
    """Fetch a single incident by ID."""
    return run_select_query(
        "SELECT * FROM incidents WHERE inc_id = ?", [inc_id]
    )


def get_app_by_id(app_id: int) -> str:
    """Fetch application details by app_id."""
    return run_select_query(
        "SELECT * FROM applications WHERE app_id = ?", [app_id]
    )


def get_app_metrics(app_id: int) -> str:
    """Fetch all metrics for an app."""
    return run_select_query(
        "SELECT * FROM app_metrics WHERE app_id = ? ORDER BY recorded_at DESC", [app_id]
    )


def get_app_configs(app_id: int) -> str:
    """Fetch all config key-values for an app."""
    return run_select_query(
        "SELECT * FROM app_configs WHERE app_id = ? ORDER BY config_key", [app_id]
    )


def get_config_by_key(app_id: int, config_key: str) -> str:
    """Fetch a specific config key for an app."""
    return run_select_query(
        "SELECT * FROM app_configs WHERE app_id = ? AND config_key = ?",
        [app_id, config_key]
    )


def get_error_logs(app_id: int) -> str:
    """Fetch all open error logs for an app ordered by occurrence count."""
    return run_select_query(
        "SELECT * FROM error_logs WHERE app_id = ? AND status='open' ORDER BY occurrence_count DESC",
        [app_id]
    )


def get_deployments(app_id: int, limit: int = 5) -> str:
    """Fetch recent deployments for an app."""
    return run_select_query(
        "SELECT * FROM deployments WHERE app_id = ? ORDER BY deployed_at DESC LIMIT ?",
        [app_id, limit]
    )


def get_service_dependencies(app_id: int) -> str:
    """Fetch all service dependencies for an app with dependency app names."""
    return run_select_query("""
        SELECT sd.*, a.app_name as depends_on_name, a.status as depends_on_status,
               a.health_score as depends_on_health
        FROM service_dependencies sd
        JOIN applications a ON sd.depends_on_app_id = a.app_id
        WHERE sd.app_id = ?
    """, [app_id])


def get_audit_logs(inc_id: str = None, table_name: str = None, record_id: int = None) -> str:
    """Fetch audit logs, optionally filtered."""
    if inc_id:
        return run_select_query(
            "SELECT * FROM audit_logs WHERE inc_id = ? ORDER BY performed_at DESC", [inc_id]
        )
    if table_name and record_id:
        return run_select_query(
            "SELECT * FROM audit_logs WHERE table_name=? AND record_id=? ORDER BY performed_at DESC",
            [table_name, record_id]
        )
    return run_select_query("SELECT * FROM audit_logs ORDER BY performed_at DESC LIMIT 20")


def get_open_incidents(priority: str = None) -> str:
    """Fetch all open incidents, optionally filtered by priority."""
    if priority:
        return run_select_query(
            "SELECT * FROM incidents WHERE status='open' AND priority=? ORDER BY created_at ASC",
            [priority]
        )
    return run_select_query(
        "SELECT * FROM incidents WHERE status='open' ORDER BY priority ASC, created_at ASC"
    )


def get_stale_dependency_checks(hours: int = 24) -> str:
    """Find dependency checks that haven't been run in N hours."""
    return run_select_query(f"""
        SELECT sd.*, a.app_name, dep.app_name as depends_on_name
        FROM service_dependencies sd
        JOIN applications a ON sd.app_id = a.app_id
        JOIN applications dep ON sd.depends_on_app_id = dep.app_id
        WHERE datetime(sd.last_checked_at) < datetime('now', '-{hours} hours')
    """)


# ═══════════════════════════════════════════════════════════════════════════
# WRITE TOOLS — Return proposals, require human approval
# ═══════════════════════════════════════════════════════════════════════════

def propose_config_update(app_id: int, config_key: str,
                           new_value: str, reason: str) -> str:
    """
    Propose a config value update. Does NOT execute.
    Returns a proposal dict for human review.
    """
    current = json.loads(get_config_by_key(app_id, config_key))
    if not current.get("rows"):
        return json.dumps({"error": f"Config key '{config_key}' not found for app_id {app_id}"})

    current_row = current["rows"][0]
    return json.dumps({
        "proposal_type": "config_update",
        "requires_approval": True,
        "app_id": app_id,
        "config_id": current_row["config_id"],
        "config_key": config_key,
        "current_value": current_row["config_value"],
        "proposed_value": new_value,
        "reason": reason,
        "sql_to_execute": f"UPDATE app_configs SET config_value='{new_value}', last_updated_at=datetime('now'), updated_by='agent-resolver' WHERE config_id={current_row['config_id']}",
    }, default=str)


def propose_app_status_update(app_id: int, new_status: str, reason: str) -> str:
    """
    Propose changing an application's status. Does NOT execute.
    """
    app = json.loads(get_app_by_id(app_id))
    if not app.get("rows"):
        return json.dumps({"error": f"App {app_id} not found"})

    current = app["rows"][0]
    return json.dumps({
        "proposal_type": "app_status_update",
        "requires_approval": True,
        "app_id": app_id,
        "app_name": current["app_name"],
        "current_status": current["status"],
        "proposed_status": new_status,
        "reason": reason,
        "sql_to_execute": f"UPDATE applications SET status='{new_status}' WHERE app_id={app_id}",
    }, default=str)


def propose_deployment_rollback(app_id: int, target_version: str, reason: str) -> str:
    """
    Propose rolling back a deployment. Does NOT execute.
    """
    app = json.loads(get_app_by_id(app_id))
    if not app.get("rows"):
        return json.dumps({"error": f"App {app_id} not found"})

    current = app["rows"][0]
    return json.dumps({
        "proposal_type": "deployment_rollback",
        "requires_approval": True,
        "app_id": app_id,
        "app_name": current["app_name"],
        "current_version": current["version"],
        "target_version": target_version,
        "reason": reason,
        "sql_to_execute": [
            f"UPDATE applications SET version='{target_version}', status='active' WHERE app_id={app_id}",
            f"UPDATE deployments SET status='rolled_back' WHERE app_id={app_id} AND status='failed'",
        ],
    }, default=str)


def execute_approved_proposal(proposal_json: str, approved_by: str, inc_id: str) -> str:
    """
    Execute a previously proposed SQL change after human approval.
    Automatically writes to audit_logs.
    """
    try:
        proposal = json.loads(proposal_json)
        conn = _conn()
        cursor = conn.cursor()
        now = datetime.now().isoformat()

        sqls = proposal.get("sql_to_execute", [])
        if isinstance(sqls, str):
            sqls = [sqls]

        for sql in sqls:
            cursor.execute(sql)

        # Write audit log
        cursor.execute("""
            INSERT INTO audit_logs
            (inc_id, action_type, table_name, record_id, old_value, new_value, performed_by, performed_at, approved_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            inc_id,
            proposal.get("proposal_type", "unknown"),
            proposal.get("proposal_type", "unknown").split("_")[0],
            proposal.get("config_id") or proposal.get("app_id"),
            proposal.get("current_value") or proposal.get("current_status") or proposal.get("current_version"),
            proposal.get("proposed_value") or proposal.get("proposed_status") or proposal.get("target_version"),
            "agent-resolver",
            now,
            approved_by,
        ))

        conn.commit()
        conn.close()
        return json.dumps({"success": True, "message": f"Change executed and logged. Approved by: {approved_by}"})
    except Exception as e:
        return json.dumps({"error": str(e)})


def update_incident_status(inc_id: str, status: str, resolution_notes: str) -> str:
    """
    Update incident status and resolution notes. Auto-executed by VMOne agent.
    """
    try:
        conn = _conn()
        cursor = conn.cursor()
        resolved_at = datetime.now().isoformat() if status in ("resolved", "closed", "escalated") else None
        cursor.execute("""
            UPDATE incidents
            SET status=?, resolution_notes=?, resolved_at=?
            WHERE inc_id=?
        """, (status, resolution_notes, resolved_at, inc_id))
        conn.commit()
        conn.close()
        return json.dumps({"success": True, "inc_id": inc_id, "new_status": status})
    except Exception as e:
        return json.dumps({"error": str(e)})


def write_audit_log(inc_id: str, action_type: str, table_name: str,
                    record_id: int, old_value: str, new_value: str,
                    performed_by: str, approved_by: str = None) -> str:
    """Write an audit log entry directly."""
    try:
        conn = _conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO audit_logs
            (inc_id, action_type, table_name, record_id, old_value, new_value,
             performed_by, performed_at, approved_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (inc_id, action_type, table_name, record_id, old_value, new_value,
              performed_by, datetime.now().isoformat(), approved_by))
        conn.commit()
        conn.close()
        return json.dumps({"success": True})
    except Exception as e:
        return json.dumps({"error": str(e)})


def update_dependency_check_time(dep_id: int) -> str:
    """Update last_checked_at for a dependency."""
    try:
        conn = _conn()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE service_dependencies SET last_checked_at=? WHERE dep_id=?",
            (datetime.now().isoformat(), dep_id)
        )
        conn.commit()
        conn.close()
        return json.dumps({"success": True, "dep_id": dep_id})
    except Exception as e:
        return json.dumps({"error": str(e)})


def mark_error_resolved(log_id: int) -> str:
    """Mark an error log entry as resolved."""
    try:
        conn = _conn()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE error_logs SET status='resolved' WHERE log_id=?", [log_id]
        )
        conn.commit()
        conn.close()
        return json.dumps({"success": True, "log_id": log_id})
    except Exception as e:
        return json.dumps({"error": str(e)})
