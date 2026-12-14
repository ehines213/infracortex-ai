
from flask import Flask, request, jsonify
import logging
import json
import hmac
from pathlib import Path
from storage import save_incident
from diagnostics import (
    diagnose_node_exporter,
    diagnose_cpu,
    diagnose_memory,
    diagnose_disk
)

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

MAX_ALERTS = 20

ALLOWED_ALERTS = {
    "HighCPUUtilization": "warning",
    "CriticalCPUUtilization": "critical",
    "HighMemoryUtilization": "warning",
    "HighDiskUtilization": "warning",
    "CriticalDiskUtilization": "critical",
    "NodeExporterDown": "critical"
}

ALLOWED_INSTANCES = {"172.17.0.1:9100"}

WEBHOOK_TOKEN = Path("/run/secrets/webhook_token").read_bytes().strip()

if not WEBHOOK_TOKEN:
    raise RuntimeError("Webhook authentication token is empty")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"}), 200


@app.route("/webhook", methods=["POST"])
def webhook():
    authorization = request.headers.get("Authorization", "")

    expected = b"Bearer " + WEBHOOK_TOKEN

    if not hmac.compare_digest(authorization.encode("utf-8"), expected):
        app.logger.warning("Unauthorized webhook request rejected")
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON payload"}), 400


    alerts = data.get("alerts")

    if not isinstance(alerts, list):
        return jsonify({"error": "Invalid alerts list"}), 400

    if not 1 <= len(alerts) <= MAX_ALERTS:
        return jsonify({"error": "Invalid alert count"}), 400

    incidents = []

    for alert in alerts:

        if not isinstance(alert, dict):
            return jsonify({"error": "Invalid alert"}), 400

        labels = alert.get("labels", {})
        annotations = alert.get("annotations", {})

        if not isinstance(labels, dict) or not isinstance(annotations, dict):
            return jsonify({"error": "Invalid alert fields"}), 400

        alert_name = labels.get("alertname")
        severity = labels.get("severity")
        instance = labels.get("instance")
        status = alert.get("status")
        summary = annotations.get("summary", "No summary")

        if (
            type(alert_name) is not str
            or alert_name not in ALLOWED_ALERTS
        ):
            return jsonify({"error": "Invalid alert name"}), 400

        if severity != ALLOWED_ALERTS[alert_name]:
            return jsonify({"error": "Invalid severity"}), 400

        if (
            type(instance) is not str
            or instance not in ALLOWED_INSTANCES
        ):
            return jsonify({"error": "Invalid instance"}), 400

        if status not in ("firing", "resolved"):
            return jsonify({"error": "Invalid status"}), 400

        if type(summary) is not str or len(summary) > 512:
            return jsonify({"error": "Invalid summary"}), 400

        incidents.append({
            "alert": alert_name,
            "severity": severity,
            "instance": instance,
            "status": status,
            "summary": summary
        })

    for incident in incidents:

        alert_name = incident["alert"]
        severity = incident["severity"]
        instance = incident["instance"]
        status = incident["status"]

        message = json.dumps({
            key: value
            for key, value in incident.items()
            if key != "summary"
        })


        if status == "resolved":
            app.logger.info(message)

        elif severity == "critical":
            app.logger.error(message)

        elif severity == "warning":
            app.logger.warning(message)

        else:
            app.logger.info(message)


        diagnostic_report = None

        if status == "firing":

            if alert_name == "NodeExporterDown":
                diagnostic_report = diagnose_node_exporter(instance)

            elif alert_name in [
                "HighCPUUtilization",
                "CriticalCPUUtilization"
            ]:
                diagnostic_report = diagnose_cpu(instance)

            elif alert_name == "HighMemoryUtilization":
                diagnostic_report = diagnose_memory(instance)

            elif alert_name in [
                "HighDiskUtilization",
                "CriticalDiskUtilization"
            ]:
                diagnostic_report = diagnose_disk(instance)

            if diagnostic_report is not None:
                app.logger.info(
                    "DIAGNOSTIC REPORT | %s",
                    json.dumps(diagnostic_report)
                )

        save_incident(incident, diagnostic_report)

    return jsonify({
        "status": "received",
        "alerts_processed": len(alerts)
    }), 200


