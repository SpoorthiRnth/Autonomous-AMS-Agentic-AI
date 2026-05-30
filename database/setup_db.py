"""
setup_db.py
Creates and seeds the SQLite database with all tables.
Run this once before starting the agent pipeline.
"""

import sqlite3
import os
from datetime import datetime, timedelta
import random

DB_PATH = os.path.join(os.path.dirname(__file__), "app_management.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables(conn):
    cursor = conn.cursor()

    # ── Applications (CMDB) ──────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            app_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            app_name     TEXT NOT NULL UNIQUE,
            environment  TEXT NOT NULL CHECK(environment IN ('prod','staging','dev')),
            owner_team   TEXT NOT NULL,
            status       TEXT NOT NULL CHECK(status IN ('active','degraded','down','maintenance')),
            version      TEXT NOT NULL,
            last_deployed_at TEXT,
            health_score INTEGER CHECK(health_score BETWEEN 0 AND 100)
        )
    """)

    # ── App Configs ──────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS app_configs (
            config_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id         INTEGER NOT NULL REFERENCES applications(app_id),
            config_key     TEXT NOT NULL,
            config_value   TEXT NOT NULL,
            last_updated_at TEXT NOT NULL,
            updated_by     TEXT NOT NULL
        )
    """)

    # ── App Metrics ──────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS app_metrics (
            metric_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id          INTEGER NOT NULL REFERENCES applications(app_id),
            metric_name     TEXT NOT NULL,
            metric_value    REAL NOT NULL,
            recorded_at     TEXT NOT NULL,
            threshold_value REAL NOT NULL,
            status          TEXT NOT NULL CHECK(status IN ('normal','warning','critical'))
        )
    """)

    # ── Error Logs ───────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS error_logs (
            log_id           INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id           INTEGER NOT NULL REFERENCES applications(app_id),
            error_code       TEXT NOT NULL,
            error_message    TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL DEFAULT 1,
            first_seen       TEXT NOT NULL,
            last_seen        TEXT NOT NULL,
            status           TEXT NOT NULL CHECK(status IN ('open','resolved','ignored'))
        )
    """)

    # ── Deployments ──────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deployments (
            deploy_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id            INTEGER NOT NULL REFERENCES applications(app_id),
            version           TEXT NOT NULL,
            environment       TEXT NOT NULL,
            status            TEXT NOT NULL CHECK(status IN ('success','failed','in_progress','rolled_back')),
            deployed_by       TEXT NOT NULL,
            deployed_at       TEXT NOT NULL,
            rollback_available INTEGER NOT NULL DEFAULT 1
        )
    """)

    # ── Service Dependencies ─────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_dependencies (
            dep_id            INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id            INTEGER NOT NULL REFERENCES applications(app_id),
            depends_on_app_id INTEGER NOT NULL REFERENCES applications(app_id),
            dependency_type   TEXT NOT NULL CHECK(dependency_type IN ('hard','soft')),
            status            TEXT NOT NULL CHECK(status IN ('healthy','degraded','down')),
            last_checked_at   TEXT NOT NULL
        )
    """)

    # ── Audit Logs ───────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            audit_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            inc_id       TEXT,
            action_type  TEXT NOT NULL,
            table_name   TEXT NOT NULL,
            record_id    INTEGER,
            old_value    TEXT,
            new_value    TEXT,
            performed_by TEXT NOT NULL,
            performed_at TEXT NOT NULL,
            approved_by  TEXT
        )
    """)

    # ── Incidents (ServiceNow mimic) ─────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            inc_id            TEXT PRIMARY KEY,
            title             TEXT NOT NULL,
            description       TEXT NOT NULL,
            priority          TEXT NOT NULL CHECK(priority IN ('P1','P2','P3','P4')),
            status            TEXT NOT NULL CHECK(status IN ('open','in_progress','resolved','escalated','closed')),
            category          TEXT NOT NULL,
            incident_type     TEXT NOT NULL,
            affected_table    TEXT,
            affected_app_id   INTEGER REFERENCES applications(app_id),
            resolution_notes  TEXT,
            created_at        TEXT NOT NULL,
            resolved_at       TEXT
        )
    """)

    conn.commit()
    print("✅ Tables created successfully.")


def seed_data(conn):
    cursor = conn.cursor()
    now = datetime.now()

    # ── Applications ─────────────────────────────────────────────────────
    apps = [
        ("payment-service",    "prod",    "payments-team",   "degraded",    "2.4.1", now - timedelta(days=2),  72),
        ("auth-service",       "prod",    "platform-team",   "active",      "1.9.0", now - timedelta(days=10), 95),
        ("inventory-service",  "prod",    "ops-team",        "active",      "3.1.0", now - timedelta(days=5),  88),
        ("notification-svc",   "prod",    "platform-team",   "down",        "1.2.3", now - timedelta(days=1),  20),
        ("reporting-service",  "staging", "data-team",       "active",      "0.9.5", now - timedelta(days=3),  91),
        ("api-gateway",        "prod",    "platform-team",   "active",      "4.0.0", now - timedelta(days=7),  97),
        ("cache-service",      "prod",    "infra-team",      "degraded",    "2.0.1", now - timedelta(days=1),  61),
        ("scheduler-service",  "prod",    "ops-team",        "active",      "1.5.2", now - timedelta(days=4),  84),
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO applications
        (app_name, environment, owner_team, status, version, last_deployed_at, health_score)
        VALUES (?,?,?,?,?,?,?)
    """, [(a[0], a[1], a[2], a[3], a[4], str(a[5]), a[6]) for a in apps])

    # ── App Configs ──────────────────────────────────────────────────────
    configs = [
        (1, "max_connections",   "5",    now - timedelta(days=3), "infra-bot"),   # Too low — incident
        (1, "timeout_seconds",   "3",    now - timedelta(days=3), "infra-bot"),   # Too low — incident
        (1, "retry_limit",       "0",    now - timedelta(days=1), "deploy-bot"),  # Zero — incident
        (2, "max_connections",   "100",  now - timedelta(days=10),"infra-bot"),
        (2, "timeout_seconds",   "30",   now - timedelta(days=10),"infra-bot"),
        (2, "retry_limit",       "3",    now - timedelta(days=10),"infra-bot"),
        (3, "max_connections",   "50",   now - timedelta(days=5), "infra-bot"),
        (3, "timeout_seconds",   "30",   now - timedelta(days=5), "infra-bot"),
        (6, "rate_limit_rps",    "1000", now - timedelta(days=7), "infra-bot"),
        (6, "circuit_breaker",   "disabled", now - timedelta(hours=5), "deploy-bot"),  # Risky — incident
        (7, "cache_ttl_seconds", "0",    now - timedelta(days=1), "deploy-bot"),  # Zero TTL — incident
        (8, "job_timeout_mins",  "5",    now - timedelta(days=4), "infra-bot"),
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO app_configs
        (app_id, config_key, config_value, last_updated_at, updated_by)
        VALUES (?,?,?,?,?)
    """, [(c[0], c[1], c[2], str(c[3]), c[4]) for c in configs])

    # ── App Metrics ──────────────────────────────────────────────────────
    metrics = [
        (1, "cpu_usage",      89.5, now - timedelta(minutes=5),  80.0, "critical"),
        (1, "memory_usage",   91.2, now - timedelta(minutes=5),  85.0, "critical"),
        (1, "error_rate",     4.8,  now - timedelta(minutes=5),  2.0,  "critical"),
        (1, "response_time",  2800, now - timedelta(minutes=5),  1000, "critical"),
        (2, "cpu_usage",      42.0, now - timedelta(minutes=5),  80.0, "normal"),
        (2, "memory_usage",   55.0, now - timedelta(minutes=5),  85.0, "normal"),
        (3, "cpu_usage",      61.0, now - timedelta(minutes=5),  80.0, "warning"),
        (3, "error_rate",     1.1,  now - timedelta(minutes=5),  2.0,  "normal"),
        (4, "cpu_usage",      5.0,  now - timedelta(minutes=5),  80.0, "normal"),
        (4, "error_rate",     100.0,now - timedelta(minutes=5),  2.0,  "critical"),
        (6, "cpu_usage",      55.0, now - timedelta(minutes=5),  80.0, "normal"),
        (7, "memory_usage",   78.0, now - timedelta(minutes=5),  85.0, "warning"),
        (7, "cache_hit_rate", 12.0, now - timedelta(minutes=5),  70.0, "critical"),  # Low hit rate
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO app_metrics
        (app_id, metric_name, metric_value, recorded_at, threshold_value, status)
        VALUES (?,?,?,?,?,?)
    """, [(m[0], m[1], m[2], str(m[3]), m[4], m[5]) for m in metrics])

    # ── Error Logs ───────────────────────────────────────────────────────
    errors = [
        (1, "ERR_DB_CONN_TIMEOUT",    "Database connection timed out",         847, now - timedelta(hours=2),  now - timedelta(minutes=3),  "open"),
        (1, "ERR_POOL_EXHAUSTED",     "Connection pool exhausted",             312, now - timedelta(hours=1),  now - timedelta(minutes=2),  "open"),
        (4, "ERR_SERVICE_UNAVAILABLE","Service unavailable - health check fail",1200,now - timedelta(hours=5),  now - timedelta(minutes=1),  "open"),
        (7, "ERR_CACHE_MISS",         "Cache miss - key not found",            560, now - timedelta(hours=3),  now - timedelta(minutes=10), "open"),
        (3, "ERR_TIMEOUT",            "Request timeout after 30s",             45,  now - timedelta(hours=6),  now - timedelta(hours=1),    "open"),
        (6, "ERR_RATE_LIMIT",         "Downstream rate limit exceeded",        89,  now - timedelta(hours=4),  now - timedelta(hours=2),    "open"),
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO error_logs
        (app_id, error_code, error_message, occurrence_count, first_seen, last_seen, status)
        VALUES (?,?,?,?,?,?,?)
    """, [(e[0], e[1], e[2], e[3], str(e[4]), str(e[5]), e[6]) for e in errors])

    # ── Deployments ──────────────────────────────────────────────────────
    deploys = [
        (1, "2.4.1", "prod",    "success",     "deploy-bot", now - timedelta(days=2),  1),
        (1, "2.4.0", "prod",    "rolled_back", "deploy-bot", now - timedelta(days=5),  0),
        (2, "1.9.0", "prod",    "success",     "deploy-bot", now - timedelta(days=10), 1),
        (4, "1.2.3", "prod",    "failed",      "deploy-bot", now - timedelta(days=1),  1),  # Failed deploy
        (4, "1.2.2", "prod",    "success",     "deploy-bot", now - timedelta(days=8),  1),
        (6, "4.0.0", "prod",    "success",     "deploy-bot", now - timedelta(days=7),  1),
        (7, "2.0.1", "prod",    "success",     "deploy-bot", now - timedelta(days=1),  1),
        (3, "3.1.0", "prod",    "in_progress", "deploy-bot", now - timedelta(hours=2), 0),  # Stuck deploy
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO deployments
        (app_id, version, environment, status, deployed_by, deployed_at, rollback_available)
        VALUES (?,?,?,?,?,?,?)
    """, [(d[0], d[1], d[2], d[3], d[4], str(d[5]), d[6]) for d in deploys])

    # ── Service Dependencies ─────────────────────────────────────────────
    deps = [
        (1, 2, "hard", "healthy",  now - timedelta(minutes=10)),  # payment → auth
        (1, 7, "hard", "degraded", now - timedelta(minutes=10)),  # payment → cache (degraded)
        (3, 4, "soft", "down",     now - timedelta(minutes=10)),  # inventory → notification (down)
        (6, 2, "hard", "healthy",  now - timedelta(minutes=10)),  # gateway → auth
        (6, 1, "hard", "degraded", now - timedelta(minutes=10)),  # gateway → payment (degraded)
        (8, 4, "soft", "down",     now - timedelta(hours=48)),    # scheduler → notification (stale check)
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO service_dependencies
        (app_id, depends_on_app_id, dependency_type, status, last_checked_at)
        VALUES (?,?,?,?,?)
    """, [(d[0], d[1], d[2], d[3], str(d[4])) for d in deps])

    # ── Incidents ────────────────────────────────────────────────────────
    incidents = [
        ("INC0001", "Payment service high CPU and memory usage",
         "payment-service is showing CPU at 89.5% and memory at 91.2%, above critical thresholds. Error rate also elevated.",
         "P1", "open", "metrics", "high_resource_usage", "app_metrics", 1),

        ("INC0002", "payment-service retry_limit config set to 0",
         "The retry_limit configuration for payment-service is set to 0, meaning the app will not retry on transient failures.",
         "P2", "open", "config", "config_value_wrong", "app_configs", 1),

        ("INC0003", "notification-svc completely down after failed deployment",
         "notification-svc health check is failing 100% of the time. Last deployment failed. Service is down.",
         "P1", "open", "availability", "service_down_after_deploy", "deployments", 4),

        ("INC0004", "cache-service cache_ttl_seconds set to 0",
         "cache-service has cache_ttl_seconds=0 causing all cache entries to expire immediately, resulting in cache miss storm.",
         "P2", "open", "config", "config_value_wrong", "app_configs", 7),

        ("INC0005", "api-gateway circuit_breaker disabled in production",
         "The circuit_breaker config for api-gateway was set to disabled 5 hours ago. This is a risk in production.",
         "P2", "open", "config", "risky_config_change", "app_configs", 6),

        ("INC0006", "inventory-service deployment stuck in_progress for 2 hours",
         "A deployment for inventory-service has been in_progress status for over 2 hours with no completion.",
         "P3", "open", "deployment", "deployment_stuck", "deployments", 3),

        ("INC0007", "payment-service dependency on cache-service is degraded",
         "payment-service has a hard dependency on cache-service which is currently in degraded state.",
         "P2", "open", "dependency", "dependency_degraded", "service_dependencies", 1),

        ("INC0008", "ERR_DB_CONN_TIMEOUT occurring 847 times in last 2 hours on payment-service",
         "Database connection timeout error spiking massively on payment-service. Likely related to low max_connections config.",
         "P1", "open", "error_logs", "error_spike", "error_logs", 1),
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO incidents
        (inc_id, title, description, priority, status, category, incident_type,
         affected_table, affected_app_id, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, [(i[0], i[1], i[2], i[3], i[4], i[5], i[6], i[7], i[8],
           str(now - timedelta(hours=random.randint(1, 6)))) for i in incidents])

    conn.commit()
    print("✅ Data seeded successfully.")
    print(f"   → {len(apps)} applications")
    print(f"   → {len(configs)} app configs")
    print(f"   → {len(metrics)} metrics")
    print(f"   → {len(errors)} error log entries")
    print(f"   → {len(deploys)} deployments")
    print(f"   → {len(deps)} service dependencies")
    print(f"   → {len(incidents)} incidents")


def init_db():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print("🗑️  Removed existing database.")
    conn = get_connection()
    create_tables(conn)
    seed_data(conn)
    conn.close()
    print(f"\n✅ Database ready at: {DB_PATH}")


if __name__ == "__main__":
    init_db()
