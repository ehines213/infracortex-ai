
import sqlite3
import time
import logging
import signal
import sys

from storage import initialize_database
from contextlib import closing
from local_analysis import (
    get_incident,
    analyze_incident,
    save_analysis
)

DB_PATH = "/data/incidents.db"
POLL_INTERVAL = 15
RETRY_INTERVAL = 60

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


def initialize_rejections():
    initialize_database(DB_PATH)


def quarantine_incident(incident_id, reason):

    with closing(sqlite3.connect(
        DB_PATH, timeout=10
    )) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:
            conn.execute("""
                INSERT OR IGNORE INTO ai_rejections (
                    incident_id,
                    rejected_at,
                    reason
                )
                VALUES (?, datetime('now'), ?)
            """, (incident_id, reason))


def get_pending_incidents():

    with closing(sqlite3.connect(
        f"file:{DB_PATH}?mode=ro",
        uri=True,
        timeout=10
    )) as conn:

        rows = conn.execute("""
            SELECT i.id
            FROM incidents i
            WHERE i.status = 'firing'
            AND NOT EXISTS (
                SELECT 1
                FROM ai_reports a
                WHERE a.incident_id = i.id
            )
            AND NOT EXISTS (
                SELECT 1
                FROM ai_rejections r
                WHERE r.incident_id = i.id
            )
            ORDER BY i.id ASC
        """).fetchall()

        return [row[0] for row in rows]


def main():

    initialize_rejections()

    logging.info("Automated AI analysis worker started")

    retry_after = {}

    while True:

        try:
            pending = get_pending_incidents()

            for incident_id in pending:

                if time.monotonic() < retry_after.get(
                    incident_id, 0
                ):
                    continue

                try:
                    logging.info(
                        "Analyzing incident %s",
                        incident_id
                    )

                    incident = get_incident(incident_id)
                    report = analyze_incident(incident)

                    if not report["analysis"]:
                        raise ValueError("Empty AI report")

                    report_id = save_analysis(
                        incident, report
                    )

                    retry_after.pop(incident_id, None)

                    logging.info(
                        "Incident %s | Report %s saved | "
                        "Completion tokens: %s | Finish: %s",
                        incident_id,
                        report_id,
                        report["usage"].get(
                            "completion_tokens"
                        ),
                        report["finish_reason"]
                    )

                
                except Exception as error:

                    logging.error(
                        "Incident %s failed: %s",
                        incident_id,
                        error
                    )

                    retry_after[incident_id] = (
                        time.monotonic() + RETRY_INTERVAL
                    )

                    if (
                        isinstance(error, ValueError)
                        and str(error).startswith(
                            ("SECURITY:", "OUTPUT:")
                        )
                    ):
                        quarantine_incident(
                            incident_id, str(error)
                        )

                        retry_after.pop(
                            incident_id, None
                        )

                        logging.warning(
                            "SECURITY | Incident %s quarantined",
                            incident_id
                        )


        except Exception as error:
            logging.error(
                "Worker database error: %s", error
            )

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    signal.signal(
        signal.SIGTERM,
        lambda *_: sys.exit(0)
    )

    main()
