# InfraCortex AI

**Secure AI-powered infrastructure intelligence and incident response platform**

Detect. Diagnose. Analyze. Secure.

InfraCortex AI is a self-hosted AIOps lab project that combines infrastructure monitoring, automated diagnostics, local large language model (LLM) inference, and security-focused application design. It turns Prometheus alerts into structured incident reports for human review without sending incident evidence to a cloud AI API or giving the model authority to execute remediation.

## Project at a glance

| Capability | Lab implementation |
| --- | --- |
| Virtualization | Two Ubuntu Server VMs on Proxmox VE |
| Monitoring | Prometheus, Node Exporter, Alertmanager |
| Application | Six Python modules across three custom Docker services |
| Local AI | llama.cpp with Qwen3-4B-Instruct-2507 (Q4_K_M) |
| Persistence | SQLite incidents, AI reports, and rejection records |
| Observability | Two Grafana dashboards with 18 panels |
| Security | Authenticated endpoints, restricted SSH forwarding, network isolation, input/output validation, quarantine |
| Validation | 51 documented application and database checks passed during lab development |

## Architecture

### Detailed Architecture Documentation

- [Network Architecture](docs/architecture/network-architecture.md)
- [Application and Security Architecture](docs/architecture/application-architecture.md)


```mermaid
flowchart TD
    subgraph MON["Monitoring VM — ubuntu-netauto01"]
        NE["Node Exporter"]
        P["Prometheus"]
        AM["Alertmanager"]
        W["Python webhook receiver"]
        DB[("SQLite")]
        AI["AI worker · network_mode: none"]
        ME["AI metrics exporter · read-only"]
        G["Grafana"]
        U["Unix domain socket"]
        T["Host SSH tunnel"]
        P -->|"Scrapes"| NE
        P -->|"Alerts"| AM
        AM -->|"Authenticated webhook"| W
        W -->|"Diagnostic queries"| P
        W -->|"Stores incidents"| DB
        AI <-->|"Reads incidents / stores reports"| DB
        ME -->|"Reads"| DB
        P -->|"Scrapes"| ME
        G -->|"Queries"| P
        AI -->|"Authenticated API request"| U
        U --> T
    end
    subgraph INF["Inference VM — ubuntu-ai01"]
        S["Restricted SSH service account"]
        L["llama.cpp · loopback TCP 8080"]
        Q["Qwen3-4B"]
        S --> L --> Q
    end
    T -->|"Encrypted SSH forwarding"| S
```

The lab uses an OPNsense firewall, a managed TP-Link switch, and VLAN 20 for the two VMs. The SSH forwarding policy limits the tunnel account to the loopback inference endpoint; same-VLAN traffic is not assumed to traverse the firewall. The monitoring UI ports are bound to loopback and accessed through administrative SSH forwards.

## Incident processing

1. Prometheus scrapes Node Exporter and evaluates CPU, memory, disk, and exporter availability alert rules.
2. Alertmanager sends authenticated firing and resolved notifications to a Python Flask webhook.
3. The webhook validates the entire alert batch, collects relevant diagnostic evidence for firing alerts, and stores incident records.
4. An independent worker polls for firing incidents without a report or quarantine record.
5. The worker minimizes and validates evidence, then requests local inference over a Unix socket backed by a restricted SSH tunnel.
6. The model produces five sections: incident summary, confirmed observations, probable causes, recommended troubleshooting, and confidence and missing evidence.
7. The application checks report structure and completion before storage. Validation failures are quarantined; temporary connection failures remain eligible for retry.
8. A read-only metrics exporter exposes incident and inference statistics to Prometheus. Engineers use Grafana and stored reports to review results.

The application does not execute the model's recommended commands. Report review status is stored as `pending` by default; a dedicated review UI and remediation workflow are outside this version's scope.

## Security engineering

For detailed vulnerability findings, remediation procedures,
security testing results, and residual risks, see the
[Security Assessment Report](docs/security-assessment.md).


| Control | Implementation |
| --- | --- |
| Authentication | Separate webhook and inference bearer credentials; webhook uses constant-time comparison |
| Network isolation | AI worker has no conventional network interface beyond loopback |
| Encrypted inference transport | Unix socket to SSH tunnel, with key-based authentication and restricted forwarding |
| Least privilege | Non-root Python containers, all Linux capabilities dropped, no-new-privileges, no Docker socket; exporter database mount is read-only |
| Input validation | Exact incident schema, allowlisted alert names and endpoint, bounded metrics, validated timestamps and test context |
| Webhook hardening | 64 KiB request limit, maximum 20 alerts, severity and target validation, full-batch validation before processing |
| Data minimization | Raw summaries, diagnostic errors and unnecessary metadata are excluded from the inference payload |
| Output validation | Five required nonempty sections, ordering, 4,000-character maximum and natural completion |
| Failure handling | Persistent quarantine with rejection reason; transient errors retried |
| Supply chain | Four monitoring image digests and Python base image digest pinned; nine Python packages pinned |

### Findings discovered during testing

| Finding | Evidence | Remediation |
| --- | --- | --- |
| SEC-001: Excessive SSH forwarding permissions | Tunnel account reached unauthorized TCP port 22 | Restricted permitted destination to loopback TCP 8080, disabled sessions and other unnecessary SSH capabilities, and retested |
| SEC-002: Indirect prompt injection | Injected instance field caused the model to return an attacker-selected test marker | Strict schema and field allowlists, output validation and quarantine; seven adversarial inputs rejected |
| SEC-003: Excessive webhook permissions | Webhook retained inference credential and socket access | Removed both from the webhook service; verified legitimate inference still worked |

Additional review corrections addressed missing database tables on fresh initialization, duplicate dashboard queries, webhook input restrictions and dependency pinning. These are lab findings, not published CVEs or a claim of complete security.

## Testing and results


### Automated Regression Testing

InfraCortex AI includes 38 reusable Python test methods
covering application security, incident validation,
credential separation, database initialization,
incident quarantine, and webhook authentication.

The tests use synthetic evidence, mocked inference requests,
and temporary SQLite databases without requiring access
to operational infrastructure or real credentials.

See the [Automated Testing Guide](tests/README.md)
for execution instructions.


All 38 automated regression tests passed inside an isolated
Docker container using the project's pinned Python 3.12
environment, with networking disabled and no access to
operational credentials or databases.

- Tests passed: 38/38
- Failures: 0
- Errors: 0
- Observed execution time: 0.089 seconds

The following checks were documented during lab development. Some use mocks or temporary databases; they are not all live end-to-end tests.

| Test group | Passed |
| --- | ---: |
| Adversarial input validation | 7/7 |
| Output validation | 5/5 |
| Quarantine behavior | 4/4 |
| Sensitive data filtering | 7/7 |
| API credential separation | 6/6 |
| Webhook credential isolation | 4/4 |
| Fresh database initialization | 5/5 |
| Webhook security validation | 13/13 |
| **Total** | **51/51** |

Additional live lab checks included unauthorized API authentication, container network isolation, unauthorized SSH forwarding, a controlled Node Exporter outage, temporary inference connection failure and recovery, and post-rebuild service health. Two historical incident reports were evaluated for model reliability; some reasoning limitations remained.

A representative stored report generated 220 completion tokens at approximately 9.06 tokens/second, with 24.18 seconds of generation and 3.30 seconds of prompt processing (27.48 seconds combined). These are observations from one CPU-based lab inference, not a latency SLA or a general benchmark.

## Dashboards

| Dashboard | Panels | Purpose |
| --- | ---: | --- |
| [Enterprise Infrastructure Monitoring](dashboards/infrastructure-monitoring-dashboard.json) | 7 | Exporter availability, uptime, CPU, memory, disk, RX and TX |
| [AI Incident Response & Inference Monitoring](dashboards/ai-observability-dashboard.json) | 11 | Report counts, backlog, pending review, stored truncations, quarantine, token metrics, inference timing and metrics exporter availability |

The JSON exports are intended for external sharing. Select your Prometheus data source when importing them. The infrastructure network throughput queries currently reference the lab NIC `enp6s18`; adjust this for other hosts. Exporter availability measures scrape success, not live LLM availability. Stored report timing is historical and excludes queue and transport overhead.

## Platform Demonstration

### AI Observability Dashboard

Real-time visibility into AI report generation, inference
performance, analysis backlog, human review status,
and incident quarantine metrics.

![AI Observability Dashboard](screenshots/ai-observability-dashboard.png)

### Infrastructure Monitoring Dashboard

Live host availability, system uptime, CPU utilization,
memory consumption, disk utilization, and network throughput.

![Infrastructure Monitoring](screenshots/infrastructure-monitoring-dashboard.png)

### AI-Generated Incident Analysis

Example of a locally generated analysis of a historical
infrastructure incident using Qwen3-4B and the infra-v5 prompt.

![AI Incident Report](screenshots/ai-incident-report.png)

### Operational Health

All seven Docker services running successfully,
with all three Prometheus scrape targets operational.

![Docker Service Health](screenshots/docker-services.png)

![Prometheus Targets](screenshots/prometheus-targets.png)

### Automated Security Regression Testing

All 38 automated regression tests passed inside an
isolated Docker container with networking disabled
and no access to operational secrets or databases.

![Security Test Results](screenshots/security-test-results.png)



## Repository layout

```text
infracortex-ai/
├── compose.yaml
├── prometheus.yml
├── alertmanager.yml
├── alert-rules.yml
├── .gitignore
├── webhook-receiver/
│   ├── app.py
│   ├── diagnostics.py
│   ├── storage.py
│   ├── local_analysis.py
│   ├── ai_worker.py
│   ├── ai_metrics.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .dockerignore
└── dashboards/
    ├── ai-observability-dashboard.json
    └── infrastructure-monitoring-dashboard.json
```

## Deployment overview


For complete installation instructions, secure inference
configuration, Docker deployment, validation procedures,
and operational troubleshooting, see the
[Deployment and Operations Guide](docs/deployment-guide.md).


This repository is a lab reference implementation, not a one-command installer. A Linux Docker Engine and Compose environment and a separately provisioned llama.cpp inference VM are required.

Before starting Compose:

- Configure the inference server with an API key, model alias `qwen3-4b`, and loopback TCP port 8080.
- Provision a restricted SSH tunnel from the monitoring host to that endpoint. Make its local Unix socket available at `/var/lib/llama-tunnel/llama.sock` and accessible to the worker's UID/GID 10001.
- Create local `secrets/webhook_token` and `secrets/llama_api_key` files containing independently generated credentials, with restricted host access and permissions allowing only the intended container readers. Match the inference key to the inference server. Never commit them.
- Create `incident-data/` writable by UID/GID 10001, with restrictive directory permissions.
- Verify the Node Exporter bind address and Prometheus target (`172.17.0.1:9100` in this lab), plus the application allowlists and prompt context if using another topology.

From the repository root on the monitoring host:

```bash
sudo docker compose config --quiet
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose exec prometheus wget -qO- http://webhook-receiver:5000/health
sudo docker compose exec prometheus wget -qO- http://ai-metrics-exporter:9101/metrics
```

The worker should become healthy once its database tables exist; this does not establish LLM connectivity. Configure Grafana's Prometheus data source at `http://prometheus:9090`, secure its administrative account, and import the two dashboards. Access the loopback UI ports using SSH local forwarding.

A full clean-environment deployment, including the external inference server and tunnel provisioning, has not yet been independently validated.

## Limitations and future work

- LLM output may be inaccurate or overly confident even after structural validation; human judgment remains required.
- Input validation mitigates the tested injection pathways but is not a guarantee against all prompt injection.
- The shared SQLite database is writable by the webhook and worker; stronger separation of write privileges is a future improvement.
- The webhook and worker do not yet use read-only root filesystems. Node Exporter requires broad host visibility.
- The worker does not currently deduplicate repeated firing notifications or cap retries for all temporary failures. Quarantine review and report approval are manual processes.
- Lab addresses, target allowlists, and model context are not fully parameterized.
- Dependency pinning supports reproducibility but does not establish that packages or images are vulnerability-free. A complete vulnerability scan and update policy remain future work.
- The database readiness check and metrics exporter scrape status do not provide continuous inference availability guarantees.

## Project purpose

InfraCortex AI demonstrates practical skills in Linux administration, network engineering, Python automation, containerization, infrastructure observability, secure AI integration, adversarial testing and software supply chain hygiene. The project prioritizes evidence-based recommendations and bounded AI permissions over autonomous remediation.
