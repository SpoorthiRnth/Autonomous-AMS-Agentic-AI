"""
incident_metadata.py
────────────────────
Resolution playbooks for every incident type.
The Orchestrator Agent uses this to know:
  - What tables to query
  - What to investigate
  - What action to take
  - Whether human approval is needed
  - How to close the incident
"""

INCIDENT_PLAYBOOKS = {

    # ─────────────────────────────────────────────────────────────────────
    # METRICS INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "high_resource_usage": {
        "description": "App CPU or memory is above critical threshold",
        "category": "metrics",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query app_metrics for the affected app — get all metrics with status=critical or warning",
            "Query the last 3 metric snapshots to see if this is a sustained trend",
            "Check app_configs for timeout_seconds, max_connections, retry_limit",
            "Check error_logs for any open errors on this app",
            "Check deployments to see if a recent deploy correlates with the spike",
        ],
        "resolution_steps": [
            "Summarize which metrics are above threshold and by how much",
            "Identify if a config change or recent deployment is the likely cause",
            "If caused by low max_connections config: recommend increasing it (requires approval)",
            "If caused by recent deployment: recommend rollback (requires approval)",
            "If no clear cause: recommend escalation to owner_team",
            "Update incident with full findings and root cause analysis",
        ],
        "auto_resolvable": False,
        "escalation_condition": "No runbook match or multiple critical metrics simultaneously",
        "resolution_query_hint": "SELECT metric_name, metric_value, threshold_value, status FROM app_metrics WHERE app_id=? ORDER BY recorded_at DESC",
    },

    "metric_threshold_breach": {
        "description": "A specific metric crossed its defined threshold",
        "category": "metrics",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query app_metrics for the specific metric and app",
            "Compare current value to threshold_value",
            "Look for correlated errors in error_logs",
            "Check if any config changes happened recently in app_configs",
        ],
        "resolution_steps": [
            "Document which metric breached and by what margin",
            "Correlate with error logs and config changes",
            "Auto-update incident with root cause",
            "Recommend config tuning if applicable",
        ],
        "auto_resolvable": True,
        "escalation_condition": "Metric value is more than 2x the threshold",
    },

    # ─────────────────────────────────────────────────────────────────────
    # CONFIG INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "config_value_wrong": {
        "description": "A config value is incorrect, zero, or dangerously low",
        "category": "config",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query app_configs for the affected app_id and config_key",
            "Read the current config_value",
            "Check what a safe/recommended value should be based on config_key name",
            "Check audit_logs to see when this value was last changed and by whom",
            "Check if this config correlates with any open error_logs",
        ],
        "resolution_steps": [
            "Present current value and proposed new value clearly",
            "PAUSE and request human approval before making any change",
            "If approved: UPDATE app_configs SET config_value=<new_value> WHERE config_id=?",
            "INSERT into audit_logs with old_value, new_value, approved_by",
            "Update incident status to resolved with resolution notes",
        ],
        "auto_resolvable": False,
        "safe_defaults": {
            "max_connections": "50",
            "timeout_seconds": "30",
            "retry_limit": "3",
            "cache_ttl_seconds": "300",
            "job_timeout_mins": "30",
            "rate_limit_rps": "500",
        },
        "escalation_condition": "Human rejects the proposed change",
    },

    "risky_config_change": {
        "description": "A config was changed to a risky value recently (e.g. circuit_breaker disabled)",
        "category": "config",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query app_configs for the affected config_key and app",
            "Check last_updated_at to confirm this is a recent change",
            "Check audit_logs for who made this change",
            "Check app_metrics to see if health degraded after the change",
            "Assess the risk: is this config critical to system stability?",
        ],
        "resolution_steps": [
            "Document the risky config, when it was changed, and the potential impact",
            "Propose reverting to a safe value",
            "PAUSE and request human approval",
            "If approved: UPDATE app_configs to safe value",
            "Log to audit_logs",
            "Resolve incident",
        ],
        "auto_resolvable": False,
        "risky_values": {
            "circuit_breaker": "disabled",
            "retry_limit": "0",
            "timeout_seconds": "0",
            "cache_ttl_seconds": "0",
        },
        "safe_revert_values": {
            "circuit_breaker": "enabled",
            "retry_limit": "3",
            "timeout_seconds": "30",
            "cache_ttl_seconds": "300",
        },
        "escalation_condition": "Human rejects revert or config change was intentional",
    },

    "config_drift": {
        "description": "Config values differ unexpectedly between environments",
        "category": "config",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query app_configs for the same app across prod and staging environments",
            "Compare config_value for key configs (max_connections, timeout_seconds, retry_limit)",
            "Identify which values differ and by how much",
        ],
        "resolution_steps": [
            "Report all drifted config keys and their values per environment",
            "Propose syncing staging to match prod for critical configs",
            "Request human approval",
            "Apply approved changes and log to audit_logs",
        ],
        "auto_resolvable": False,
        "escalation_condition": "More than 5 configs are drifted",
    },

    # ─────────────────────────────────────────────────────────────────────
    # AVAILABILITY INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "service_down_after_deploy": {
        "description": "Service went down following a deployment",
        "category": "availability",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query applications table to confirm status=down",
            "Query deployments to find the most recent deployment for this app",
            "Check if deployment status=failed",
            "Check error_logs for ERR_SERVICE_UNAVAILABLE or similar",
            "Check if rollback_available=1 on the last successful deployment",
        ],
        "resolution_steps": [
            "Confirm the service is down and correlate with failed deployment",
            "Find the last successful deployment version with rollback_available=1",
            "PAUSE and request human approval to rollback",
            "If approved: UPDATE deployments SET status=rolled_back, UPDATE applications SET version=<prev_version>, status=active",
            "Log to audit_logs",
            "Resolve incident",
        ],
        "auto_resolvable": False,
        "escalation_condition": "No rollback available or service was already down before deploy",
    },

    "service_degraded": {
        "description": "Service is partially available but health score is low",
        "category": "availability",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query applications for health_score",
            "Query app_metrics for all critical/warning metrics",
            "Query service_dependencies to check if a dependency is causing degradation",
            "Query error_logs for active errors",
        ],
        "resolution_steps": [
            "Identify root cause: metrics, dependency, or config",
            "Document findings in incident",
            "Auto-resolve if root cause is identified and documented",
            "Escalate if multiple simultaneous causes",
        ],
        "auto_resolvable": True,
        "escalation_condition": "health_score < 30",
    },

    # ─────────────────────────────────────────────────────────────────────
    # DEPLOYMENT INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "deployment_stuck": {
        "description": "A deployment has been in_progress status for too long",
        "category": "deployment",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query deployments for status=in_progress for this app",
            "Calculate how long the deployment has been running (deployed_at vs now)",
            "Check if app metrics show any degradation during this window",
            "Check error_logs for any deployment-related errors",
        ],
        "resolution_steps": [
            "Confirm deployment is stuck (> 30 minutes in_progress)",
            "Report duration and any associated errors",
            "Propose marking deployment as failed and reverting",
            "PAUSE for human approval",
            "If approved: UPDATE deployments SET status=failed, restore previous version",
            "Log to audit_logs",
        ],
        "auto_resolvable": False,
        "stuck_threshold_minutes": 30,
        "escalation_condition": "Deployment has been running > 4 hours",
    },

    "deployment_failed": {
        "description": "A deployment completed with failed status",
        "category": "deployment",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query deployments for status=failed",
            "Find the last successful deployment for this app",
            "Check rollback_available flag",
            "Check app health_score and error_logs post-deployment",
        ],
        "resolution_steps": [
            "Document the failed deployment details",
            "Identify the last stable version to rollback to",
            "Request human approval for rollback",
            "If approved: execute rollback",
            "Verify app health post-rollback",
        ],
        "auto_resolvable": False,
        "escalation_condition": "No rollback available",
    },

    # ─────────────────────────────────────────────────────────────────────
    # DEPENDENCY INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "dependency_degraded": {
        "description": "A hard dependency of the app is in degraded or down state",
        "category": "dependency",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query service_dependencies for this app where status != healthy",
            "For each degraded/down dependency: query its applications record",
            "Check if the dependency itself has an open incident",
            "Assess impact: is this a hard or soft dependency?",
        ],
        "resolution_steps": [
            "List all unhealthy dependencies and their current status",
            "For hard dependencies: escalate as this will directly impact the app",
            "For soft dependencies: document and monitor",
            "Check if dependency has its own incident open — if not, create one",
            "Update this incident with dependency root cause",
        ],
        "auto_resolvable": True,
        "escalation_condition": "Hard dependency is completely down",
    },

    "stale_dependency_check": {
        "description": "Dependency health check has not been run in over 24 hours",
        "category": "dependency",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query service_dependencies WHERE last_checked_at < now - 24 hours",
            "Identify which dependencies have stale checks",
            "Check current application status of those dependencies",
        ],
        "resolution_steps": [
            "Report all stale dependency checks",
            "Update last_checked_at to current time (auto — no approval needed)",
            "Flag any dependencies that are actually down based on app status",
            "Resolve incident",
        ],
        "auto_resolvable": True,
        "escalation_condition": "Stale check reveals a previously unknown outage",
    },

    # ─────────────────────────────────────────────────────────────────────
    # ERROR LOG INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "error_spike": {
        "description": "An error code is occurring at abnormally high frequency",
        "category": "error_logs",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query error_logs for the affected app ordered by occurrence_count DESC",
            "Identify the top error code and its message",
            "Cross-reference with app_configs — does a config value explain the error?",
            "Check app_metrics for correlated metric degradation",
            "Check deployments for recent changes",
        ],
        "resolution_steps": [
            "Identify root cause from the error code and message",
            "If ERR_DB_CONN_TIMEOUT or ERR_POOL_EXHAUSTED: check max_connections config",
            "If ERR_CACHE_MISS: check cache_ttl_seconds config",
            "If ERR_SERVICE_UNAVAILABLE: check service status and deployments",
            "Document root cause and recommended fix in incident",
            "If fix is a config change: trigger a new config incident (requires approval)",
            "Mark error_logs entry as resolved if root cause addressed",
        ],
        "auto_resolvable": True,
        "error_to_config_mapping": {
            "ERR_DB_CONN_TIMEOUT": {"table": "app_configs", "key": "max_connections", "safe_value": "50"},
            "ERR_POOL_EXHAUSTED": {"table": "app_configs", "key": "max_connections", "safe_value": "50"},
            "ERR_CACHE_MISS": {"table": "app_configs", "key": "cache_ttl_seconds", "safe_value": "300"},
            "ERR_TIMEOUT": {"table": "app_configs", "key": "timeout_seconds", "safe_value": "30"},
        },
        "escalation_condition": "Error count > 1000 in last hour or unknown error code",
    },

    "recurring_resolved_error": {
        "description": "An error that was previously resolved is occurring again",
        "category": "error_logs",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query error_logs for errors with status=resolved but last_seen is recent",
            "Check if the fix from last time (in audit_logs) was properly applied",
            "Check if a new deployment reverted a previous config fix",
        ],
        "resolution_steps": [
            "Confirm error is recurring",
            "Check audit_logs for last resolution",
            "Determine if config was reverted by deployment",
            "Re-apply fix with approval if needed",
        ],
        "auto_resolvable": False,
        "escalation_condition": "Same error has recurred more than 3 times",
    },

    # ─────────────────────────────────────────────────────────────────────
    # AUDIT INCIDENTS
    # ─────────────────────────────────────────────────────────────────────
    "missing_audit_trail": {
        "description": "A config or status change happened with no audit log entry",
        "category": "audit",
        "requires_human_approval": False,
        "investigation_steps": [
            "Query app_configs for recently updated records (last_updated_at within 24hrs)",
            "For each recent change: check audit_logs for a matching record",
            "Identify gaps where no audit entry exists",
        ],
        "resolution_steps": [
            "Report all config changes missing audit entries",
            "Insert a retrospective audit log entry flagged as 'retroactive'",
            "Update incident with findings",
            "Resolve — but flag for team review",
        ],
        "auto_resolvable": True,
        "escalation_condition": "More than 10 changes missing audit trail",
    },
}


def get_playbook(incident_type: str) -> dict:
    """Return the playbook for a given incident type, or a generic fallback."""
    return INCIDENT_PLAYBOOKS.get(incident_type, {
        "description": "Unknown incident type",
        "category": "unknown",
        "requires_human_approval": True,
        "investigation_steps": [
            "Query the affected_table for the affected_record_id",
            "Review all related tables for anomalies",
            "Summarize findings",
        ],
        "resolution_steps": [
            "Document findings",
            "Escalate to owner team",
        ],
        "auto_resolvable": False,
        "escalation_condition": "Always escalate unknown incident types",
    })


def list_incident_types() -> list:
    return list(INCIDENT_PLAYBOOKS.keys())
