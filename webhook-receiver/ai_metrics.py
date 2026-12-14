
import sqlite3
import json
import math
import logging

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB_PATH = "file:/data/incidents.db?mode=ro"

logging.basicConfig(level=logging.INFO)


def collect_metrics():

    with closing(sqlite3.connect(
        DB_PATH, uri=True, timeout=5
    )) as conn:

        conn.execute("BEGIN")

        metrics = {
            "ai_reports_stored": conn.execute(
                "SELECT COUNT(*) FROM ai_reports"
            ).fetchone()[0],

            "ai_reports_pending_review": conn.execute("""
                SELECT COUNT(*) FROM ai_reports
                WHERE review_status = 'pending'
            """).fetchone()[0],

            "ai_incidents_pending_analysis": conn.execute("""
                SELECT COUNT(*) FROM incidents i
                WHERE i.status = 'firing'
                AND NOT EXISTS (
                    SELECT 1 FROM ai_reports a
                    WHERE a.incident_id = i.id
                )
                AND NOT EXISTS (
                    SELECT 1 FROM ai_rejections r
                    WHERE r.incident_id = i.id
                )
            """).fetchone()[0],

            "ai_incidents_quarantined": conn.execute("""
                SELECT COUNT(*) FROM ai_rejections
            """).fetchone()[0],

            "ai_security_rejections": conn.execute("""
                SELECT COUNT(*) FROM ai_rejections
                WHERE reason LIKE 'SECURITY:%'
            """).fetchone()[0],

            "ai_output_rejections": conn.execute("""
                SELECT COUNT(*) FROM ai_rejections
                WHERE reason LIKE 'OUTPUT:%'
            """).fetchone()[0],

            "ai_reports_truncated": conn.execute("""
                SELECT COUNT(*) FROM ai_reports
                WHERE finish_reason = 'length'
            """).fetchone()[0]
        }

        latest = conn.execute("""
            SELECT usage, timings
            FROM ai_reports
            ORDER BY id DESC LIMIT 1
        """).fetchone()

        if latest:

            usage = json.loads(latest[0] or "{}")
            timings = json.loads(latest[1] or "{}")

            metrics.update({
                "ai_latest_completion_tokens":
                    usage.get("completion_tokens"),

                "ai_latest_prompt_tokens":
                    usage.get("prompt_tokens"),

                "ai_latest_tokens_per_second":
                    timings.get("predicted_per_second"),

                "ai_latest_generation_seconds":
                    timings["predicted_ms"] / 1000
                    if "predicted_ms" in timings else None,

                "ai_latest_prompt_seconds":
                    timings["prompt_ms"] / 1000
                    if "prompt_ms" in timings else None
            })

    lines = []

    for name, value in metrics.items():

        if isinstance(value, (int, float)):
            if math.isfinite(value):

                lines.append(f"# TYPE {name} gauge")
                lines.append(f"{name} {value}")

    return "\n".join(lines) + "\n"


class MetricsHandler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.path != "/metrics":
            self.send_error(404)
            return

        try:
            body = collect_metrics().encode()

        except Exception:
            logging.exception("Metrics collection failed")
            self.send_error(503)
            return

        self.send_response(200)

        self.send_header(
            "Content-Type",
            "text/plain; version=0.0.4; charset=utf-8"
        )

        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":

    logging.info("AI metrics exporter started on port 9101")

    server = ThreadingHTTPServer(
        ("0.0.0.0", 9101),
        MetricsHandler
    )

    server.serve_forever()
