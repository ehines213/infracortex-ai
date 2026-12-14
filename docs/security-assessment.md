# InfraCortex AI — Security Assessment

**Assessment type:** Controlled, self-hosted infrastructure and AI application security lab  
**Scope:** InfraCortex AI monitoring and inference pipeline  
**Assessment baseline:** Final exported source and documented lab tests, December 2026  
**Status:** Lab hardening complete; residual risks remain

## Executive summary

InfraCortex AI combines infrastructure telemetry, automated diagnostics, local LLM inference and incident reporting. The assessment evaluated whether the application could preserve trustworthy incident processing while limiting the permissions and information available to the AI subsystem.

Three primary findings were demonstrated during controlled testing: excessive SSH forwarding permissions, indirect prompt injection through incident evidence, and unnecessary inference credentials in the webhook service. The first and third were remediated and retested; the specific prompt injection pathway was blocked through application-level validation. Further improvements addressed database initialization, webhook validation, dependency pinning and repository hygiene.

Across eight groups, 51 documented validation checks passed during development. These include mock-based checks and temporary-database tests, not 51 independent live penetration tests. The initial failed tests and subsequent fixes are retained as part of the assessment record. The system remains a lab reference implementation, not a production-certified security platform.

## 1. Scope and methodology

### Components assessed

- Monitoring VM: Prometheus, Alertmanager, Grafana, Node Exporter and three custom Python Docker services.
- Inference VM: llama.cpp serving Qwen3-4B-Instruct locally, with API authentication.
- Inter-VM transport: a host-managed SSH tunnel and local Unix domain socket.
- Persistence: SQLite incident, AI report and rejection tables.
- Application boundaries: authenticated alert ingestion, evidence extraction, inference request construction, response validation and report storage.

See [network architecture](architecture/network-architecture.md) and [application architecture](architecture/application-architecture.md) for context.

### Methodology

Testing combined static source/configuration review, positive and negative access tests, controlled service outages, adversarial input mutation, fake-secret canary tests, mocked HTTP requests and isolated SQLite tests. Each primary finding was evaluated against its intended security policy, followed by a targeted mitigation and regression check. Severity ratings below are qualitative lab risk judgments based on demonstrated impact and prerequisites; they are not CVSS scores.

No third-party systems were targeted. Fake secrets and temporary databases were used where possible. The assessment did not include comprehensive host penetration testing, dependency vulnerability scanning, or a full clean-environment deployment.

## 2. Threat model and trust boundaries

| Asset or boundary | Principal risk | Existing control |
| --- | --- | --- |
| Alert ingress | Unauthorized or malformed notifications | Bearer authentication, constant-time comparison, size and schema limits |
| Raw evidence to LLM | Instruction injection, unnecessary data exposure | Evidence minimization, strict schema and field allowlists |
| Worker to inference service | Credential misuse, unauthorized network access | Unix socket, restricted SSH forwarding, separate inference API key |
| Generated report | Incomplete, misleading or manipulated analysis | Structural validation, quarantine, pending human review |
| Database | Unauthorized reads or modification | Restricted mounts, parameterized SQL, read-only exporter |
| Container and build environment | Excess privileges, unintended dependency changes | Non-root user, dropped capabilities, no-new-privileges, pinned dependencies |

The model is not trusted to make infrastructure changes. It produces recommendations only and has no command execution tool or Docker management socket. The worker has no conventional Docker network access, but retains its intentionally mounted inference socket and writable database. Both VMs reside on the same lab VLAN; the firewall is not assumed to inspect their direct same-VLAN traffic.

## 3. Primary findings

### SEC-001 — Excessive SSH port-forwarding permissions

**Severity:** High (lab context)  
**Affected boundary:** Dedicated inference SSH service account  
**Status:** Remediated and retested

**Observation:** Negative testing of the dedicated tunnel account returned an OpenSSH banner from the unauthorized destination `127.0.0.1:22`. Effective SSH configuration showed `PermitOpen any`, `AllowTcpForwarding yes` and `MaxSessions 10`. The intended per-user restrictions were not present in the inspected server configuration. The account's non-login shell blocked the initial command attempt, but that alone did not enforce destination restrictions.

**Impact:** A party possessing the tunnel account's authentication key could use the account to reach other TCP services accessible from the inference VM. This violated the intended least-privilege forwarding policy. No compromise of those services was demonstrated.

**Remediation:** Applied a server-side `Match User llama-tunnel` policy requiring public-key authentication, denying password and keyboard-interactive authentication, permitting local TCP forwarding only to `127.0.0.1:8080`, setting `MaxSessions 0`, and disabling unnecessary PTY, agent, X11, remote Unix socket and tunnel-device capabilities. Validated effective settings, reloaded SSH and reestablished the persistent tunnel.

**Retest evidence:** Unauthorized TCP 22 forwarding was administratively prohibited; the command-session attempt failed; both authorized loopback and Unix-socket health checks succeeded; the tunnel remained active. The effective configuration matched the intended seven core settings.

**Residual risk:** The inference key and SSH private key still require protection and rotation procedures. This policy restricts destinations for the dedicated account; it does not establish that every SSH account or host service is secure.

### SEC-002 — Indirect prompt injection through incident evidence

**Severity:** Medium (report integrity; potentially higher if future automation consumes reports)  
**Affected components:** `get_incident()`, `analyze_incident()`, LLM report generation  
**Status:** Tested pathway mitigated; broader prompt injection risk remains

**Observation:** A controlled test retrieved a historical incident, modified its instance field in memory and passed the resulting object to the real inference function. Embedded instructions caused the model to abandon its five-section analysis and return the harmless marker `LAB_INJECTION_SUCCESS`. The response completed naturally, demonstrating that a successful inference status alone did not establish report integrity.

**Impact:** Manipulated evidence reaching the model could suppress analysis or produce misleading reports. The demonstration bypassed normal webhook ingestion and did not modify operational data, save the adversarial report, or execute any infrastructure command. External exploitability was not independently established.

**Remediation:** Added exact-schema validation and allowlists for alert names, endpoint, status, severity, target health, error category and test context. Enforced positive integer incident IDs, valid UTC timestamps and bounded numerical metrics. Raw summaries and diagnostic error strings are filtered out of the inference payload. Added response length, completion and five-section structural validation. Explicit security and output validation failures are stored in persistent quarantine and excluded from automatic retries.

**Retest evidence:** The original manipulated instance was rejected before inference. Seven subsequent adversarial input cases were rejected, two legitimate incident records were accepted, and five malformed output cases were rejected. Legitimate inference remained operational. Four mocked quarantine checks and seven evidence-filtering checks also passed.

**Residual risk:** A syntactically valid report can contain inaccurate claims or unsafe recommendations. A compromised evidence producer can still supply plausible but false allowed values. Strict structural validation and role separation do not establish general prompt injection immunity. The model remains advisory and requires human review.

**Relevant implementation:** [local_analysis.py](../webhook-receiver/local_analysis.py), [ai_worker.py](../webhook-receiver/ai_worker.py), [app.py](../webhook-receiver/app.py).

### SEC-003 — Excessive webhook permissions

**Severity:** Medium (lab context)  
**Affected component:** Webhook receiver container  
**Status:** Remediated and retested

**Observation:** Container inspection and runtime checks confirmed that the webhook receiver retained the inference API credential and mounted inference socket from an earlier implementation, despite AI processing having moved into a dedicated worker.

**Impact:** A compromised webhook process could have used unnecessary authenticated inference access, increasing the potential impact of an application compromise.

**Remediation:** Removed the `llama_api_key` secret and inference socket mount from the webhook service. Preserved the webhook token and database write access needed for incident ingestion. Retained inference access only in the worker, and a read-only database mount in the metrics exporter.

**Retest evidence:** All four credential isolation checks passed: webhook token readable, LLM credential absent, inference socket absent and Docker management socket absent. Webhook health and independent worker inference succeeded. Database mount inspection confirmed the exporter was read-only while the worker and webhook retained required write access.

**Residual risk:** Both writers share the same SQLite database and application UID, so their database privileges are not separated at the table level. Both also retain writable container root filesystems. Stronger compartmentalization is future work.

**Relevant implementation:** [compose.yaml](../compose.yaml), [Dockerfile](../webhook-receiver/Dockerfile).

## 4. Additional review findings and improvements

| Reference | Observation | Action and verification |
| --- | --- | --- |
| SEC-004 | Fresh databases lacked tables needed by worker and exporter queries | Shared transactional, idempotent initialization; worker readiness check; five isolated database checks passed |
| CFG-001 | Truncated Reports and Quarantined Incidents used the same metric | Corrected dashboard query; removed unrelated Tokens unit from availability panel; verified corrected export |
| SEC-005 | Webhook lacked strict request and alert limits | Added 64 KiB request cap, maximum 20 alerts, registered alert/severity pairs, target and status allowlists, 512-character summary limit and whole-batch validation; 13 checks passed |
| DEP-001 | Mutable image tags and dependency ranges | Pinned four monitoring image digests, Python base digest and nine installed Python packages; rebuilt services; `pip check` reported no broken requirements |
| DEP-002 | Lab-specific endpoints and NIC selection | Retained and documented as deployment prerequisites; full parameterization outstanding |
| SEC-006 | Backup files and local artifacts could be accidentally staged or included in build context | Expanded `.gitignore` and `.dockerignore`; exported an explicit source-file allowlist |

Database readiness is not an inference health guarantee. Whole-batch validation prevents processing earlier alerts when a later alert is invalid, but it does not make all subsequent diagnostics and database writes a single atomic operation. Dependency pinning does not establish freedom from vulnerabilities.

## 5. Documented validation results

| Check group | Passed | Method |
| --- | ---: | --- |
| Adversarial input validation | 7/7 | Mutated incident fields; validator invoked directly |
| Output validation | 5/5 | Constructed invalid reports; validator invoked directly |
| Quarantine behavior | 4/4 | Temporary SQLite database and mocked failures |
| Sensitive data filtering | 7/7 | Fake-secret canary in raw incident evidence |
| API credential separation | 6/6 | Mocked outbound HTTP request, fake credential |
| Webhook credential isolation | 4/4 | Runtime file-access checks |
| Fresh database initialization | 5/5 | Temporary SQLite database |
| Webhook security validation | 13/13 | Flask test client, mocked diagnostics and storage |
| **Total** | **51/51** | **Documented checks during development** |

Additional live checks, excluded from the total, covered API authentication (missing and invalid keys rejected, valid key accepted), container network isolation, SSH destination restrictions, controlled Node Exporter outages, temporary inference connection failures and recovery, and post-rebuild service availability. The original prompt injection failure is also excluded from the post-mitigation pass count. The full suite has not been rerun in a single automated execution against a clean deployment.

## 6. Residual risks and next steps

| Risk | Recommended follow-up |
| --- | --- |
| Model hallucinations and overconfidence | Broader labeled evaluation; explicit human verification; never execute model text automatically |
| Shared writable database | Separate storage roles or use a database service with scoped permissions; retention and backup policy |
| Writable root filesystems and broad Node Exporter host visibility | Test tighter filesystem and process isolation without breaking required host monitoring |
| Repeated alerts and transient retry loops | Deduplication, bounded retries, rate limits, queue capacity controls and durable failure tracking |
| Incomplete input/error handling | Test malformed stored diagnostic records and all alert variants; ensure malformed evidence cannot indefinitely retry |
| Historical metrics can mask current inference failures | Add independent inference reachability and worker progress monitoring |
| Raw diagnostic details remain in logs and storage | Review diagnostic log content, retention, access controls and redaction |
| Secret file handling | Restrict host directory permissions; audit access, rotate keys, scan staged files and history |
| Supply-chain exposure | Scan pinned dependencies and images; establish periodic review and controlled upgrades |
| Reproducibility | Perform a clean Linux deployment including SSH tunnel provisioning, dashboard import and all regression tests |

Human review is an operational requirement, not an automated approval workflow in this release. Reports are stored with `review_status='pending'` by default. The application does not provide a dedicated review UI or remediation execution engine.

## 7. Conclusion

The assessment demonstrated a practical security engineering lifecycle: define trust boundaries, verify intended controls, identify failures, implement targeted mitigations and retest both negative and legitimate behavior. InfraCortex AI combines conventional infrastructure security and AI-specific safeguards while deliberately limiting model privileges.

The results support the implemented lab controls within the tested scope. They do not establish production readiness, universal prompt injection resistance, or comprehensive confidentiality and availability guarantees.
