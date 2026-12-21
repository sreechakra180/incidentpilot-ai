import { Plug } from "lucide-react";
import { useState } from "react";
import { useToast } from "../context/ToastContext";
import { errorMessage, post } from "../services/api";
import { Button, ErrorNote, inputCls } from "./ui";

interface Field { key: string; label: string; placeholder: string; required?: boolean; multiline?: boolean }
interface Kind { label: string; url?: string; auth?: string; note: string; fields: Field[] }

const CA: Field = { key: "ca_cert", label: "Cluster CA certificate (PEM, only for a private CA)", placeholder: "-----BEGIN CERTIFICATE-----", multiline: true };
const KINDS: Record<string, Kind> = {
  kubernetes: {
    label: "Kubernetes", url: "https://cluster.example.com:6443", auth: "bearer",
    note: "Reads workloads, pods, events and pod metrics in one namespace. Use a read-only service account token; it needs no access to Secrets.",
    fields: [{ key: "namespace", label: "Namespace", placeholder: "default", required: true }, CA],
  },
  loki: {
    label: "Grafana Loki", url: "https://loki.example.com", auth: "bearer",
    note: "Pulls warning and error lines. The service comes from the service_name, app or container label unless you name another.",
    fields: [
      { key: "selector", label: "Stream selector", placeholder: '{namespace="shop"}' },
      { key: "service_label", label: "Service label", placeholder: "service_name" },
      { key: "tenant_id", label: "Tenant ID", placeholder: "only for multi-tenant Loki" },
    ],
  },
  elasticsearch: {
    label: "Elasticsearch / OpenSearch", url: "https://elastic.example.com:9200", auth: "api_key",
    note: "Pulls warning and error documents from an index pattern.",
    fields: [
      { key: "index", label: "Index pattern", placeholder: "logs-*" },
      { key: "service_field", label: "Service field", placeholder: "service.name" },
    ],
  },
  prometheus: {
    label: "Prometheus", url: "https://prometheus.example.com", auth: "bearer",
    note: "Runs one query per metric and stores the results for one service. Custom PromQL can be set through the API.",
    fields: [{ key: "service", label: "Service these metrics belong to", placeholder: "checkout-api", required: true }],
  },
  opentelemetry: { label: "OpenTelemetry", note: "Push-based: send data with an ingestion token.", fields: [] },
  github: { label: "GitHub Actions (deployments)", note: "Push-based: report deployments with an ingestion token.", fields: [] },
};
const AUTH: Record<string, string> = { bearer: "Bearer token", basic: "Basic (user:password)", api_key: "API key" };

/** Adds a connection to a project, then reads from it once so a wrong URL or credential shows immediately. */
export function IntegrationForm({ projectId, onSaved }: { projectId: number | null; onSaved: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState("kubernetes");
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [auth, setAuth] = useState("bearer");
  const [secret, setSecret] = useState("");
  const [interval, setIntervalS] = useState(30);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const spec = KINDS[kind];

  const pick = (k: string) => {
    setKind(k);
    setAuth(KINDS[k].auth ?? "bearer");
    setValues({});
    setErr(null);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId) return setErr("Select or create a project first.");
    setBusy(true);
    setErr(null);
    try {
      const filled = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
      const created = await post<{ id: number }>(`/projects/${projectId}/integrations`, {
        kind, name: name.trim() || spec.label, poll_interval_seconds: interval,
        config: spec.url ? { url: url.trim(), auth, ...filled } : {},
        secret: spec.url && secret.trim() ? secret.trim() : null,
      });
      const res = await post<{ ok: boolean; message: string }>(`/projects/${projectId}/integrations/${created.id}/test`, {});
      toast(res.message, res.ok ? "ok" : "bad");
      setName("");
      setUrl("");
      setSecret("");
      setValues({});
      onSaved();
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorNote error={err} />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-xs text-mute">
          Type
          <select className={`${inputCls} mt-1.5`} value={kind} onChange={(e) => pick(e.target.value)}>
            {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </label>
        <label className="block text-xs text-mute">
          Name
          <input className={`${inputCls} mt-1.5`} value={name} minLength={2} maxLength={128} onChange={(e) => setName(e.target.value)} placeholder={spec.label} />
        </label>
      </div>
      <p className="text-xs text-faint">{spec.note}</p>
      {spec.url && (
        <>
          <label className="block text-xs text-mute">
            URL
            <input className={`${inputCls} mt-1.5`} type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder={spec.url} />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            {spec.fields.map((f) => (
              <label key={f.key} className={`block text-xs text-mute ${f.multiline ? "sm:col-span-2" : ""}`}>
                {f.label}
                {f.multiline ? (
                  <textarea className={`${inputCls} mt-1.5 font-mono text-xs`} rows={2} value={values[f.key] ?? ""} placeholder={f.placeholder}
                    onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
                ) : (
                  <input className={`${inputCls} mt-1.5`} required={f.required} value={values[f.key] ?? ""} placeholder={f.placeholder}
                    onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
                )}
              </label>
            ))}
            <label className="block text-xs text-mute">
              Authentication
              <select className={`${inputCls} mt-1.5`} value={auth} onChange={(e) => setAuth(e.target.value)}>
                {Object.entries(AUTH).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="block text-xs text-mute">
              Credential (stored encrypted)
              <input className={`${inputCls} mt-1.5`} type="password" autoComplete="new-password" value={secret} onChange={(e) => setSecret(e.target.value)}
                placeholder="leave empty if not required" />
            </label>
            <label className="block text-xs text-mute">
              Poll every (seconds)
              <input className={`${inputCls} mt-1.5`} type="number" min={10} max={3600} value={interval} onChange={(e) => setIntervalS(Number(e.target.value))} />
            </label>
          </div>
        </>
      )}
      <div className="flex justify-end">
        <Button kind="primary" type="submit" disabled={busy}><Plug size={14} /> {busy ? "Connecting…" : "Save and connect"}</Button>
      </div>
    </form>
  );
}
