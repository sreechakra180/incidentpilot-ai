# Kubernetes lab

A throwaway cluster for trying the Kubernetes and Loki connectors against real failures: `storefront → cart → inventory`
under constant load in k3s, with their logs in Loki. Needs Docker. Everything listens on `127.0.0.1` only.

```powershell
docker compose -f infrastructure/k8s-lab/compose.yaml up -d
```

IncidentPilot refuses private addresses unless told otherwise, so start the backend with
`ALLOW_PRIVATE_INTEGRATION_URLS=true`. Get the read-only token and the cluster's CA certificate:

```powershell
docker exec incidentpilot-k8s-lab-k3s-1 kubectl -n shop create token incidentpilot --duration=24h
```

```powershell
docker exec incidentpilot-k8s-lab-k3s-1 cat /var/lib/rancher/k3s/server/tls/server-ca.crt
```

In **Integrations**, add to a project of its own:

- **Kubernetes:** `https://127.0.0.1:6443`, namespace `shop`, the token and the CA certificate, every 10 s
- **Loki:** `http://127.0.0.1:3100`, no credential, every 10 s

Let it run two minutes for a baseline, then break something:

| Failure | Command |
|---|---|
| Release with a memory leak, killed after two to three minutes | `docker exec incidentpilot-k8s-lab-k3s-1 kubectl -n shop set env deployment/cart LEAK_KB=200` |
| Release whose image does not exist | `docker exec incidentpilot-k8s-lab-k3s-1 kubectl -n shop set image deployment/cart app=python:0.0-missing` |
| Repair either one | `docker exec incidentpilot-k8s-lab-k3s-1 kubectl -n shop rollout undo deployment/cart` |

After the repair, run **Recovery verification** on the incident: it reads the cluster again.

```powershell
docker compose -f infrastructure/k8s-lab/compose.yaml down --volumes
```

**HTTPS-scanning antivirus** may replace the cluster's certificate, and the connector then correctly refuses to connect.
Pulling images inside k3s can fail for the same reason; pull them on the host and import them:
`docker save <image> | docker exec -i incidentpilot-k8s-lab-k3s-1 ctr -n k8s.io images import -`
