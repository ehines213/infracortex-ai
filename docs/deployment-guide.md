# InfraCortex AI — Deployment and Operations Guide

> Reference deployment for an isolated Linux homelab. This is not a production installation or a tested one-command installer.

## 1. Deployment prerequisites

Use two Ubuntu Linux VMs (the reference inference host uses Ubuntu 24.04 LTS). The lab allocation was 2 vCPU / 4 GiB RAM for monitoring and 4 vCPU / 12 GiB RAM for CPU inference. Allow disk space for the GGUF model, Docker images, SQLite and monitoring volumes. Docker Engine with Compose v2, OpenSSH, Python 3.12 for local tests, Git, curl and OpenSSL are required where applicable. Install Docker using the [official Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/). Examples assume a rootful Docker engine without user namespace remapping. Adapt UID mappings for other configurations.

The monitoring VM must reach the inference VM over TCP 22. Restrict SSH to authorized management and monitoring hosts. Do not expose TCP 8080, Grafana, Prometheus or Alertmanager directly to the Internet. Both VMs may share a lab VLAN; the worker's isolation comes from its Docker configuration, not a separate VLAN for each container.

All commands below are for a **new isolated deployment**, not an upgrade to a running installation. Never overwrite existing keys, databases or SSH configuration. Replace `AI_VM_IP`, `MONITOR_VM_IP`, `AI_ADMIN` and path placeholders with local values. The examples use `netadmin` as the inference service account; adjust if different. Repository source paths are relative to the repository root.

## 2. Prepare the inference VM

As the non-root inference service account (`netadmin` in the reference lab), install build tools and obtain llama.cpp:

```bash
sudo apt update
sudo apt install -y git build-essential cmake libcurl4-openssl-dev libssl-dev openssl curl openssh-server
cd "$HOME"
git clone https://github.com/ggml-org/llama.cpp.git
cd llama.cpp
git checkout 918fe468d
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release -j 4 --target llama-server
./build/bin/llama-server --help
```

The abbreviated commit is the reference lab's reported revision; confirm it resolves and record the full commit (`git rev-parse HEAD`). The build commands are a proposed reproduction procedure, not an independently validated build of that revision. If it fails, consult the checked-out revision's build instructions rather than silently changing versions.

Obtain `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` from the [model repository](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF). Review its license, record the downloaded revision and SHA-256, and put it in `$HOME/models/`. The GGUF is not distributed with this project.

```bash
mkdir -p "$HOME/models"
sha256sum "$HOME/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
install -d -m 700 "$HOME/.config/llama"
# Fresh installation only; do not regenerate an existing key.
(umask 077; set -o noclobber; openssl rand -hex 32 > "$HOME/.config/llama/api-key")
```

Create `/etc/systemd/system/llama-server.service` with `sudoedit`. Substitute the actual username and paths:

```ini
[Unit]
Description=InfraCortex local inference server
After=network.target

[Service]
Type=simple
User=netadmin
WorkingDirectory=/home/netadmin/llama.cpp
ExecStart=/home/netadmin/llama.cpp/build/bin/llama-server -m /home/netadmin/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf --alias qwen3-4b -t 4 -c 4096 --parallel 1 --host 127.0.0.1 --port 8080 --api-key-file /home/netadmin/.config/llama/api-key --metrics
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now llama-server
sudo systemctl status llama-server --no-pager
curl --fail http://127.0.0.1:8080/health
ss -ltn | grep ':8080'
```

Wait until the model loads. The listener must be on loopback, not `0.0.0.0`. Verify protected API requests without a key fail (for example `/v1/models`); health endpoints can be unauthenticated. The API alias must be `qwen3-4b` because the worker currently hardcodes it.

## 3. Establish restricted SSH transport

The worker uses `/llama-tunnel/llama.sock` inside the container, backed by `/var/lib/llama-tunnel/llama.sock` on the monitoring host. It does not have a Docker network interface other than loopback. A host SSH client transports requests to inference TCP 8080.

The following service-account and unit configuration is a **reference template** consistent with the application contract. It is not a copy of the original host's systemd files. Validate it on a fresh test VM.

### 3.1 Monitoring VM: dedicated client account and key

```bash
sudo useradd --system --create-home --home-dir /var/lib/infracortex-ssh --shell /usr/sbin/nologin infracortex-tunnel
sudo install -d -m 700 -o infracortex-tunnel /var/lib/infracortex-ssh/.ssh
sudo -u infracortex-tunnel ssh-keygen -t ed25519 -N '' -f /var/lib/infracortex-ssh/.ssh/id_ed25519
sudo cat /var/lib/infracortex-ssh/.ssh/id_ed25519.pub
```

Copy **only the public key** to the inference administrator through a trusted channel. The private key remains on the monitoring VM. Do not place it inside the project. A dedicated unattended key has no passphrase in this template; protect the account, key file and host accordingly.

### 3.2 Inference VM: restricted server account

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin llama-tunnel
TUNNEL_HOME=$(getent passwd llama-tunnel | cut -d: -f6)
sudo install -d -m 700 -o llama-tunnel "$TUNNEL_HOME/.ssh"
sudoedit "$TUNNEL_HOME/.ssh/authorized_keys"
sudo chown llama-tunnel:"$(id -gn llama-tunnel)" "$TUNNEL_HOME/.ssh/authorized_keys"
sudo chmod 600 "$TUNNEL_HOME/.ssh/authorized_keys"
```

Add the actual monitoring public key as one line. Optionally restrict its source with `from="MONITOR_VM_IP"` when the address is static and observed correctly by sshd. A key-level defense-in-depth template is:

```text
restrict,port-forwarding,permitopen="127.0.0.1:8080" ssh-ed25519 REPLACE_WITH_ACTUAL_PUBLIC_KEY
```

Append this scoped block at the end of `/etc/ssh/sshd_config` (or use an appropriately scoped configuration fragment after reviewing inclusion order). Keep an existing administrator session open while testing:

```text
Match User llama-tunnel
    AuthenticationMethods publickey
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AllowTcpForwarding local
    PermitOpen 127.0.0.1:8080
    AllowStreamLocalForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
    PermitTunnel no
    PermitUserRC no
    MaxSessions 0
```

```bash
sudo sshd -t
sudo systemctl reload ssh
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Confirm the effective settings with `sshd -T -C user=llama-tunnel,host=monitor,addr=MONITOR_VM_IP` (substitute the actual address). `MaxSessions 0` prevents shell/subsystem sessions while still permitting forwarding. The local Unix listener connects to a remote **TCP** destination, so server-side stream-local forwarding is not required. Do not weaken restrictions to troubleshoot an account authentication failure; check sshd logs, account status and key ownership.

### 3.3 Monitoring VM: verified host key and socket permissions

Obtain the inference VM host public key fingerprint through the trusted administrator session above. Collect its public host key on the monitoring VM, compare the fingerprint out of band, and only install it if it matches:

```bash
ssh-keyscan -t ed25519 AI_VM_IP > /tmp/infracortex-known-host
ssh-keygen -lf /tmp/infracortex-known-host
# Continue only after checking the fingerprint.
sudo install -m 600 -o infracortex-tunnel /tmp/infracortex-known-host /var/lib/infracortex-ssh/.ssh/known_hosts
rm /tmp/infracortex-known-host
```

The Python containers run as UID/GID 10001. Check `getent group 10001` before creating a group; if absent, create it using `sudo groupadd --gid 10001 infracortex-app`. If present, ensure its membership is suitable before reuse. Create the socket directory owned by the tunnel service account, with group 10001 and setgid so the socket inherits the group:

```bash
sudo install -d -m 2750 -o infracortex-tunnel -g 10001 /var/lib/llama-tunnel
```

Create `/etc/systemd/system/llama-tunnel.service` using `sudoedit`; replace `AI_VM_IP`:

```ini
[Unit]
Description=InfraCortex restricted inference tunnel
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=infracortex-tunnel
ExecStart=/usr/bin/ssh -N -T -i /var/lib/infracortex-ssh/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/var/lib/infracortex-ssh/.ssh/known_hosts -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StreamLocalBindUnlink=yes -o StreamLocalBindMask=0117 -L /var/lib/llama-tunnel/llama.sock:127.0.0.1:8080 llama-tunnel@AI_VM_IP
Restart=always
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now llama-tunnel
sudo systemctl status llama-tunnel --no-pager
sudo stat -c '%a %u %g %n' /var/lib/llama-tunnel /var/lib/llama-tunnel/llama.sock
sudo curl --unix-socket /var/lib/llama-tunnel/llama.sock --fail http://localhost/health
```

Expect directory group 10001 and a socket with group 10001 and mode 660 (or equivalent verified least-privilege access). Do not use chmod 777. Verify the socket is usable by the worker after starting Compose. The template omits the optional loopback TCP 18080 listener used for troubleshooting in the original lab. The host SSH connection and API key are separate controls.

Negative tests: confirm this key cannot open shell sessions or forward to remote port 22. A local forward binding alone does not prove the server allowed the destination: attempt a connection through the forward and check the SSH diagnostic output. See the security assessment for the historical findings.

## 4. Prepare the monitoring stack

Obtain the repository files and enter its root. Ensure `compose.yaml`, `prometheus.yml`, `alertmanager.yml`, `alert-rules.yml` and `webhook-receiver/` are present. Install Docker Engine and Compose v2 before proceeding.

```bash
docker --version
sudo docker compose version
sudo docker network inspect bridge --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
ip -4 addr show docker0
```

The checked-in configuration expects Docker's default bridge address `172.17.0.1` and a Node Exporter target of `172.17.0.1:9100`. If the bridge differs, update the exporter bind argument in `compose.yaml`, the target in `prometheus.yml`, `ALLOWED_INSTANCES` in `app.py`, and the target validation in `local_analysis.py` consistently. Update regression fixtures and verify queries in dashboards and diagnostics. Do not broaden the allowlist to arbitrary destinations. Ensure port 9100 is not in use and firewall rules allow the Compose monitoring network to reach it without exposing the exporter unnecessarily.

### 4.1 Local secret files and persistent database directory

From the repository root, for a fresh deployment only:

```bash
sudo install -d -m 700 -o root -g root secrets
sudo install -d -m 700 -o 10001 -g 10001 incident-data
sudo sh -c 'umask 077; set -C; openssl rand -hex 32 > secrets/webhook_token'
```

Transfer the inference API key securely to a private temporary file on the monitoring host, then install it without printing it. For example, from a trusted administrator shell use `scp AI_ADMIN@AI_VM_IP:/home/netadmin/.config/llama/api-key` to a file in a private directory (with permissions 0700), if the admin has read access. Use `sudo install -m 400 -o root -g root /path/to/private/key secrets/llama_api_key` on a fresh deployment and remove the temporary copy. The key must match the server exactly.

File-backed Compose secrets may preserve source permissions and are read by non-root container processes. In this rootful lab setup use a root-owned 0700 parent directory, with readable mounted files:

```bash
sudo chmod 0444 secrets/webhook_token secrets/llama_api_key
sudo stat -c '%a %u %g %n' secrets secrets/* incident-data
```

The parent directory blocks ordinary host-user traversal; the selected mounted secret is readable by its intended container. Docker administrators/root are trusted. This is not an encrypted secret store. For shared hosts use explicit per-service UID/group ACLs or an appropriate secrets manager and verify readability. Never publish secret files or use the same token for both services.

## 5. Build and start

```bash
sudo docker compose config --quiet
sudo docker compose pull prometheus grafana node-exporter alertmanager
sudo docker compose build webhook-receiver ai-worker ai-metrics-exporter
sudo docker compose up -d
sudo docker compose ps
```

Four monitoring images and the Python base image use pinned digests; nine Python dependencies use exact versions. These pins improve reproducibility but do not guarantee secure dependencies or identical builds on all platforms. If a digest or package cannot be obtained, record and test any replacement. Do not silently revert to `latest`.

The worker creates all three SQLite tables on startup. Its health check tests schema availability, not inference connectivity. The metrics exporter waits for worker health during Compose startup. Seven containers should be running, with the worker healthy. Check logs before proceeding if a service repeatedly restarts:

```bash
sudo docker compose logs --tail=50 ai-worker webhook-receiver ai-metrics-exporter
sudo docker compose exec ai-worker python -m pip check
sudo docker compose exec prometheus wget -qO- http://webhook-receiver:5000/health
sudo docker compose exec prometheus wget -qO- http://ai-metrics-exporter:9101/metrics
```

Check the worker's actual socket and API access without exposing the key:

```bash
sudo docker compose exec -T ai-worker python - <<'PY'
import http.client, socket
from pathlib import Path
c = http.client.HTTPConnection('localhost', timeout=15)
c.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
c.sock.settimeout(15)
c.sock.connect('/llama-tunnel/llama.sock')
c.request('GET', '/v1/models', headers={'Authorization': 'Bearer ' + Path('/run/secrets/llama_api_key').read_text().strip()})
r = c.getresponse()
print('Authenticated inference API status:', r.status)
assert r.status == 200
c.close()
PY
```

Check that only the webhook and Alertmanager receive the webhook token, only the worker receives the inference key/socket, and the exporter has a read-only database mount. Use `docker compose config` or inspect mounts, not the contents of secret files. Avoid sharing raw logs or environment dumps publicly.

## 6. Access the monitoring interfaces

From an administrator workstation, substitute the monitoring VM address and authorized SSH username:

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:3000:127.0.0.1:3000 -L 127.0.0.1:9090:127.0.0.1:9090 -L 127.0.0.1:9093:127.0.0.1:9093 netadmin@MONITOR_VM_IP
```

Keep the session open. In a local browser:

| Interface | URL |
| --- | --- |
| Grafana | http://127.0.0.1:3000 |
| Prometheus | http://127.0.0.1:9090 |
| Alertmanager | http://127.0.0.1:9093 |

Change Grafana's initial administrator password immediately on a fresh install. In Grafana, add a Prometheus data source with URL `http://prometheus:9090` (container DNS, not workstation localhost), save and test. Import the two JSON dashboard files under `dashboards/`, mapping `DS_PROMETHEUS` to this data source. Verify 11 AI panels and 7 infrastructure panels. The RX/TX queries use `enp6s18` in the reference lab: change both to your actual monitored interface if necessary. In Prometheus Targets, confirm `prometheus`, `node-exporter`, and `ai-metrics` are UP. Review the six alert rules.

## 7. Controlled end-to-end smoke test

Perform only on your isolated lab. This deliberately interrupts monitoring and creates test incident/report records. Do not run it on infrastructure that other people depend on. Verify the stack is healthy and note the baseline report count first.

```bash
sudo docker compose stop node-exporter
```

Observe Prometheus: the `NodeExporterDown` rule becomes firing after its one-minute condition plus scrape/evaluation timing. Alertmanager groups notifications with a 30-second initial wait; delivery can take longer if prior alerts exist. Follow logs:

```bash
sudo docker compose logs -f --tail=20 webhook-receiver ai-worker
```

Exit the log follow with Ctrl+C. **Always restore monitoring**, whether the test passed or failed:

```bash
sudo docker compose start node-exporter
```

Check the following: a firing incident was persisted; the worker produced a structured five-section report or logged an explicit validation/retry failure; successful reports increase stored/pending review counts; target returns UP; Alertmanager eventually sends the resolved event. A real exporter outage is not automatically tagged synthetic by this procedure, so document the test context separately and do not present it as a production incident. The model can make incorrect inferences; inspect the report before treating the smoke test as successful.

Read-only database inspection:

```bash
sudo docker compose exec -T ai-worker python - <<'PY'
import sqlite3
with sqlite3.connect('file:/data/incidents.db?mode=ro', uri=True) as c:
    for table in ('incidents', 'ai_reports', 'ai_rejections'):
        print(table, c.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0])
    print(c.execute('SELECT id, incident_id, review_status FROM ai_reports ORDER BY id DESC LIMIT 5').fetchall())
PY
```

Reports are recommendations, not commands. `pending` is a stored review state; no approval UI or automated remediation is implemented.

## 8. Regression tests

From the repository root on a separate Python 3.12 environment:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r webhook-receiver/requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

See [testing instructions](../tests/README.md) for Windows commands and scope. There are 38 reusable methods: 25 core methods independently passed against the uploaded source in a separate Python 3.13 environment; 13 webhook methods were prepared and syntax-checked but not independently executed in that environment. Run the entire suite in the pinned dependency environment and record the actual results. The earlier 51 lab checks are a separate historical count, not an additional suite total.

## 9. Operations and troubleshooting

| Symptom | Check |
| --- | --- |
| Worker unhealthy | `incident-data` ownership 10001:10001, schema initialization, worker logs |
| Inference connection refused or timeout | Inference VM, llama-server and tunnel service status; socket path, key and permissions |
| HTTP 401 from inference | API key matches the server; secret file is readable inside worker |
| Webhook rejects legitimate alert | Alert name, severity and exact instance match allowlists; webhook token matches Alertmanager |
| Node Exporter DOWN | Docker bridge IP, listener, firewall and `node-exporter` logs |
| Grafana network panel empty | Correct interface label; sufficient scrape history; data source mapping |
| Incident quarantined | Inspect rejection reason; fix evidence or output issue; do not bypass validation or automatically delete rejections |
| High backlog | Worker logs, inference availability, report generation duration and retry state |

Use `journalctl -u llama-tunnel -n 50 --no-pager` on monitoring VM and `journalctl -u llama-server -n 50 --no-pager` on inference VM. Avoid logging keys or exposing sensitive evidence. Temporary inference failures are retried; security/output validation failures are quarantined. There is no deduplication, automatic remediation or production alert-delivery guarantee.

### Shutdown and restart

On the monitoring VM, from the repository root:

```bash
sudo docker compose stop
```

Shut down the monitoring VM cleanly, then the inference VM, then the virtualization host if required. On restart, bring the inference VM and server up first, then the monitoring VM and tunnel; finally run `sudo docker compose up -d` and recheck all services. Stopped `unless-stopped` containers may need explicit startup. Do not run `docker compose down -v` for routine shutdown: it removes named persistent volumes.

For backups, use SQLite's backup API or stop writers before copying the database; protect the backup and store it outside the repository. Back up Grafana/Prometheus/Alertmanager volumes according to their respective documentation. Test restoration. Rotate both credentials separately and recreate/restart their consuming services as necessary.

## 10. Validation scope and next steps

The original lab ran the seven-container stack, used a restricted SSH tunnel, produced AI reports and passed selected security checks. The pinned rebuild was checked for running services, webhook health, exporter metrics and dependency consistency. This guide is derived from the final source archive and the recorded lab architecture; its host service templates and the complete fresh-install procedure have not been executed end to end by the document author. Model file hash, full llama.cpp revision and fresh deployment results must be recorded by the installer. A dependency/image vulnerability scan remains outstanding. Application validation does not prove immunity to prompt injection or model hallucinations.

For more details: [network architecture](architecture/network-architecture.md), [application architecture](architecture/application-architecture.md), [security assessment](security-assessment.md), and [main README](../README.md).

### Reference documentation

- [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- [Qwen3 model files](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF)
- [OpenSSH server configuration](https://man.openbsd.org/sshd_config) and [client configuration](https://man.openbsd.org/ssh_config)
- [Docker Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/)
