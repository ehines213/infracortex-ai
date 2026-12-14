
import sqlite3
import json
from contextlib import closing
from datetime import datetime, timezone

DB_PATH = "/data/incidents.db"


def save_incident(incident, diagnostic_report=None):

    with closing(sqlite3.connect(DB_PATH, timeout=5)) as conn:
        with conn:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    alert_name TEXT NOT NULL,
                    severity TEXT,
                    instance TEXT,
                    status TEXT,
                    summary TEXT,
                    diagnostics TEXT
                )
            """)

            conn.execute("""
                INSERT INTO incidents (
                    timestamp,
                    alert_name,
                    severity,
                    instance,
                    status,
                    summary,
                    diagnostics
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now(timezone.utc).isoformat(),
                incident["alert"],
                incident["severity"],
                incident["instance"],
                incident["status"],
                incident["summary"],
                json.dumps(diagnostic_report)
                if diagnostic_report is not None else None
            ))



def initialize_database(db_path=DB_PATH):

    with closing(sqlite3.connect(
        db_path, timeout=10
    )) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    alert_name TEXT NOT NULL,
                    severity TEXT,
                    instance TEXT,
                    status TEXT,
                    summary TEXT,
                    diagnostics TEXT
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS ai_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL,
                    generated_at TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    analysis TEXT NOT NULL,
                    finish_reason TEXT,
                    evidence TEXT NOT NULL,
                    usage TEXT,
                    timings TEXT,
                    review_status TEXT NOT NULL
                        DEFAULT 'pending',
                    FOREIGN KEY (incident_id)
                        REFERENCES incidents(id)
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS
                    idx_ai_reports_incident
                ON ai_reports(incident_id)
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS ai_rejections (
                    incident_id INTEGER PRIMARY KEY,
                    rejected_at TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    FOREIGN KEY (incident_id)
                        REFERENCES incidents(id)
                )
            """)

