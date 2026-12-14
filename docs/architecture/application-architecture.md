# InfraCortex AI | Application and security architecture

The seven Docker services run on the monitoring VM. The inference server runs separately on the AI VM. Arrows describe request initiation or data movement as labeled; return traffic is omitted for readability.

```mermaid
flowchart TB
    ADMIN["Engineer<br/>SSH-forwarded monitoring UIs<br/>Manual report review"]
    subgraph MON["ubuntu-netauto01 · monitoring VM"]
        subgraph HOST["Host network and storage"]
            NE["Node Exporter · Docker service<br/>Host network · TCP 9100"]
            DB[("SQLite<br/>Incidents · Reports · Rejections")]
            TUN["Host SSH tunnel<br/>Unix socket · restricted access"]
        end
        subgraph BRIDGE["Docker Compose bridge network"]
            direction TB
            PROM["Prometheus<br/>Scrapes · alert rules"]
            AM["Alertmanager<br/>Bearer-authenticated alerts"]
            WEB["Flask webhook<br/>Batch validation · diagnostics"]
            EXP["AI metrics exporter<br/>Read-only DB mount"]
            GRAF["Grafana<br/>18 custom panels"]
            PROM -->|"Firing / resolved alerts"| AM
            AM -->|"HTTP webhook · TCP 5000"| WEB
            WEB -->|"Diagnostic API queries"| PROM
            GRAF -->|"PromQL queries"| PROM
            PROM -->|"Scrape · TCP 9101"| EXP
        end
        subgraph ISO["Isolated container · network_mode: none"]
            WORK["AI worker<br/>Minimize and validate input<br/>Validate output · quarantine failures"]
        end
        PROM -->|"Scrape · TCP 9100"| NE
        WEB -->|"Write incident records"| DB
        WORK <-->|"Read incidents / write reports and rejections"| DB
        EXP -->|"Read metrics only"| DB
        WORK -->|"Unix socket + inference bearer key"| TUN
    end
    subgraph AI["ubuntu-ai01 · inference VM"]
        SSH["Restricted SSH account<br/>Key authentication · no shell"]
        LLM["llama.cpp · loopback TCP 8080<br/>API key required"]
        MODEL["Qwen3-4B-Instruct-2507<br/>Q4_K_M · CPU inference"]
        SSH -->|"PermitOpen 127.0.0.1:8080"| LLM
        LLM --> MODEL
    end
    TUN -->|"Encrypted SSH forwarding · TCP 22"| SSH
    ADMIN -.->|"Grafana UI · SSH tunnel"| GRAF
    ADMIN -.->|"Inspect reports manually"| DB
    classDef monitor fill:#dbeafe,stroke:#2563eb,color:#172554,stroke-width:1.5px
    classDef secure fill:#dcfce7,stroke:#15803d,color:#14532d,stroke-width:1.5px
    classDef data fill:#fef3c7,stroke:#b45309,color:#78350f,stroke-width:1.5px
    classDef neutral fill:#e2e8f0,stroke:#64748b,color:#0f172a,stroke-width:1.5px
    class PROM,AM,GRAF,NE,EXP monitor
    class WEB,WORK,TUN,SSH,LLM,MODEL secure
    class DB data
    class ADMIN neutral
```

## Incident processing and defensive controls

```mermaid
flowchart TD
    A["Alertmanager notification"] --> B{"Authenticate and validate<br/>complete webhook batch"}
    B -->|Invalid| X["HTTP rejection · no diagnostics or writes"]
    B -->|Valid| C["Collect diagnostics for firing alerts<br/>Persist incident"]
    C --> D["Worker polls eligible firing records"]
    D --> E{"Minimized incident schema valid?"}
    E -->|No| Q["Persistent quarantine<br/>Manual investigation"]
    E -->|Yes| F["Authenticated local inference<br/>Restricted SSH tunnel"]
    F -->|Transient connection error| R["Retry after delay"]
    R --> D
    F -->|Response| G{"Complete five-section<br/>report structure?"}
    G -->|No| Q
    G -->|Yes| H["Store report<br/>Review status: pending"]
    H --> I["Human evaluates evidence and recommendations"]
    classDef reject fill:#fee2e2,stroke:#b91c1c,color:#7f1d1d
    classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
    classDef retry fill:#fef3c7,stroke:#b45309,color:#78350f
    class X,Q reject
    class H,I good
    class R retry
```

## Least-privilege matrix

| Access | Webhook receiver | AI worker | AI metrics exporter |
| --- | --- | --- | --- |
| Conventional Docker networking | Yes | No (loopback only) | Yes |
| Webhook credential | Yes | No | No |
| Inference credential | No | Yes | No |
| Inference Unix socket | No | Yes | No |
| SQLite mount | Read/write | Read/write | Read-only |
| Docker socket | Absent | Absent | Absent |
| Runtime UID/GID | 10001 | 10001 | 10001 |
| Linux capabilities | All dropped | All dropped | All dropped |
| No new privileges | Enabled | Enabled | Enabled |
| Read-only root filesystem | No | No | Yes |

## Scope and residual risk

- The bearer credentials are separate; their values are never included in these diagrams. The Alertmanager-to-webhook connection is HTTP on the internal Docker network, not TLS. The inter-VM inference hop is encrypted by SSH.
- The worker cannot initiate conventional network connections, but it deliberately has access to a host-mounted Unix socket and a shared writable database.
- Output validation checks structure and completion, not factual correctness. The model has no remediation execution tools. Human review is manual in this release, not a dedicated approval UI.
- The worker health check verifies database readiness, and the exporter availability metric verifies scrape success; neither proves live LLM availability.
- Node Exporter uses host networking and host PID visibility with a read-only root mount. Stronger host and database isolation, deduplication, bounded retries, and a complete clean deployment/security scan remain future work.

See the [network architecture](network-architecture.md) for the logical lab topology.
