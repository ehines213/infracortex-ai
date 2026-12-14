
import json
from urllib.request import urlopen
from urllib.parse import urlencode
import math

PROMETHEUS_URL = "http://prometheus:9090"


def diagnose_node_exporter(instance):
    report = {
        "diagnostic": "Node Exporter availability",
        "instance": instance
    }

    try:
        with urlopen(
            f"{PROMETHEUS_URL}/api/v1/targets",
            timeout=5
        ) as response:
            data = json.load(response)

        targets = data["data"]["activeTargets"]

        for target in targets:
            labels = target.get("labels", {})

            if (
                labels.get("job") == "node-exporter"
                and labels.get("instance") == instance
            ):
                report["health"] = target.get("health")
                report["scrape_url"] = target.get("scrapeUrl")
                report["last_error"] = target.get("lastError")
                report["last_scrape"] = target.get("lastScrape")

                return report

        report["error"] = "Monitoring target not found"

    except Exception as error:
        report["error"] = str(error)

    return report

def query_metric(query, instance):
    parameters = urlencode({"query": query})
    url = f"{PROMETHEUS_URL}/api/v1/query?{parameters}"

    try:
        with urlopen(url, timeout=5) as response:
            data = json.load(response)

        results = data["data"]["result"]

        for result in results:
            labels = result.get("metric", {})

            if labels.get("instance") == instance:
                value = float(result["value"][1])

                if math.isfinite(value):
                    return round(value, 2)

        return None

    except Exception:
        return None


def diagnose_cpu(instance):
    return {
        "diagnostic": "CPU utilization",
        "instance": instance,
        "cpu_usage_percent": query_metric(
            '100 - (avg by (instance) (rate(node_cpu_seconds_total{mode="idle",job="node-exporter"}[5m])) * 100)',
            instance
        ),
        "system_load_1m": query_metric(
            'node_load1{job="node-exporter"}',
            instance
        )
    }


def diagnose_memory(instance):
    return {
        "diagnostic": "Memory utilization",
        "instance": instance,
        "memory_usage_percent": query_metric(
            '100 * (1 - (node_memory_MemAvailable_bytes{job="node-exporter"} / node_memory_MemTotal_bytes{job="node-exporter"}))',
            instance
        ),
        "available_memory_mib": query_metric(
            'node_memory_MemAvailable_bytes{job="node-exporter"} / 1024 / 1024',
            instance
        )
    }


def diagnose_disk(instance):
    return {
        "diagnostic": "Root filesystem utilization",
        "instance": instance,
        "disk_usage_percent": query_metric(
            '100 * (1 - (node_filesystem_avail_bytes{job="node-exporter",mountpoint="/"} / node_filesystem_size_bytes{job="node-exporter",mountpoint="/"}))',
            instance
        ),
        "available_disk_gib": query_metric(
            'node_filesystem_avail_bytes{job="node-exporter",mountpoint="/"} / 1024 / 1024 / 1024',
            instance
        )
    }
