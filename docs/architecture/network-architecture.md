# InfraCortex AI | Network architecture

This diagram shows the logical network and virtualization topology of the lab. It intentionally omits home-network addresses, management IPs and physical port assignments.

```mermaid
flowchart TB
    subgraph EDGE["Network access and routing"]
        direction LR
        WAN["Internet / upstream home network"]
        FW["OPNsense<br/>Lab routing and firewall"]
        SW["TP-Link Omada SG3210<br/>Managed VLAN-aware switch"]
        WAN --- FW
        FW --- SW
    end
    subgraph PVE["Proxmox VE · Lenovo ThinkCentre M920"]
        BR["vmbr0 · VLAN-aware virtual bridge"]
        subgraph VLAN["VLAN 20 · application workload network"]
            direction LR
            MON["ubuntu-netauto01<br/>Monitoring and incident processing<br/>2 vCPU · 4 GiB RAM"]
            INF["ubuntu-ai01<br/>Local LLM inference<br/>4 vCPU · 12 GiB RAM"]
            MON -->|"Restricted SSH · TCP 22"| INF
        end
        BR --- MON
        BR --- INF
    end
    SW ---|"VLAN-capable uplink"| BR
    ADMIN["Administrative workstation<br/>Windows PowerShell and browser"]
    ADMIN -.->|"SSH local forwarding · TCP 22"| MON
    ADMIN -.->|"Administrative SSH · TCP 22"| INF
    classDef infra fill:#e2e8f0,stroke:#64748b,color:#0f172a,stroke-width:1.5px
    classDef workload fill:#dbeafe,stroke:#2563eb,color:#172554,stroke-width:1.5px
    classDef security fill:#dcfce7,stroke:#15803d,color:#14532d,stroke-width:1.5px
    class WAN,SW,BR,ADMIN infra
    class MON,INF workload
    class FW security
```

## Network and access boundaries

| Component | Function |
| --- | --- |
| OPNsense | Lab gateway, routing and firewall policy at routed boundaries. |
| Managed switch | VLAN-capable connectivity for the physical lab and virtualization host. |
| Proxmox VE | Hosts the two Ubuntu workloads; both VMs are attached to VLAN 20. |
| Monitoring VM | Hosts seven Docker services, the incident database and the client side of the inference tunnel. |
| Inference VM | Runs llama.cpp with Qwen3-4B; inference listens on loopback TCP 8080. |
| Administrative workstation | Accesses the loopback-bound monitoring interfaces through SSH forwards. |

| Interface | Exposure on the lab hosts |
| --- | --- |
| Grafana | Monitoring VM loopback TCP 3000 |
| Prometheus | Monitoring VM loopback TCP 9090 |
| Alertmanager | Monitoring VM loopback TCP 9093 |
| llama.cpp inference | Inference VM loopback TCP 8080 |
| SSH | Authorized administrative sessions and a restricted inference-forwarding account |

**Scope:** This is a logical topology, not a cable-level diagram. Links represent connectivity, not dedicated physical paths. The two workloads share a VLAN; their traffic is not assumed to pass through OPNsense. The application enforces additional isolation and authentication independently of the firewall. The precise upstream attachment and switch port assignments are not asserted here.

See the [application architecture](application-architecture.md) for the Docker services, data flow and inference trust boundaries.
