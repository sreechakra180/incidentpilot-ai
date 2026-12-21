import { KeyRound, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { IntegrationForm } from "../components/IntegrationForm";
import { Button, ErrorNote, PageHeader, Panel, Section, inputCls } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { API_ORIGIN, del, errorMessage, get, post } from "../services/api";
import { ago, humanize } from "../utils/format";

interface Project { id: number; name: string; environment: string }
interface Token { id: number; name: string; token_prefix: string; created_by: string; revoked_at: string | null; last_used_at: string | null }
interface Integration { id: number; kind: string; name: string; config: { url?: string }; last_status: string; last_error: string | null; last_checked_at: string | null }

export default function IntegrationsPage() {
  const toast = useToast();
  const { data: projects } = usePoll(() => get<Project[]>("/projects"), 10000);
  const [projId, setProjId] = useState<number | null>(null);
  const activeProj = projId ?? projects?.[0]?.id ?? null;

  const { data: tokens, refresh: refTokens } = usePoll(
    () => (activeProj ? get<Token[]>(`/projects/${activeProj}/tokens`) : Promise.resolve([])), 8000, [activeProj]);
  const { data: integrations, refresh: refInt } = usePoll(
    () => (activeProj ? get<Integration[]>(`/projects/${activeProj}/integrations`) : Promise.resolve([])), 8000, [activeProj]);

  const [tokName, setTokName] = useState("prod-collector");
  const [revealedToken, setRevealedToken] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const createToken = async () => {
    if (!activeProj) return;
    setErr(null);
    try {
      const res = await post<{ token: string }>(`/projects/${activeProj}/tokens`, { name: tokName });
      setRevealedToken(res.token);
      toast("Ingestion token created. Copy it now!", "ok");
      refTokens();
    } catch (e) { setErr(errorMessage(e)); }
  };

  const rotateToken = async (id: number) => {
    if (!activeProj) return;
    try {
      const res = await post<{ token: string }>(`/projects/${activeProj}/tokens/${id}/rotate`, {});
      setRevealedToken(res.token);
      toast("Token rotated.", "ok");
      refTokens();
    } catch (e) { toast(errorMessage(e), "bad"); }
  };

  const revokeToken = async (id: number) => {
    if (!activeProj) return;
    try {
      await post(`/projects/${activeProj}/tokens/${id}/revoke`, {});
      toast("Token revoked.", "ok");
      refTokens();
    } catch (e) { toast(errorMessage(e), "bad"); }
  };

  const testInt = async (id: number) => {
    if (!activeProj) return;
    try {
      const r = await post<{ ok: boolean; message: string }>(`/projects/${activeProj}/integrations/${id}/test`, {});
      toast(r.message, r.ok ? "ok" : "bad");
      refInt();
    } catch (ex) { toast(errorMessage(ex), "bad"); }
  };

  const removeInt = async (i: Integration) => {
    if (!activeProj || !window.confirm(`Remove "${i.name}"? Its stored credential is deleted; telemetry already collected is kept.`)) return;
    try {
      await del(`/projects/${activeProj}/integrations/${i.id}`);
      toast("Integration removed.", "ok");
      refInt();
    } catch (ex) { toast(errorMessage(ex), "bad"); }
  };

  return (
    <>
      <PageHeader title="Integrations & Ingestion" intro="Read from Kubernetes, Loki, Elasticsearch and Prometheus, or push telemetry with a project token." />
      <ErrorNote error={err} />

      {projects && projects.length > 0 && (
        <div className="mb-4 flex items-center gap-2 text-sm">
          <span className="text-mute">Project:</span>
          <select className={inputCls} value={activeProj ?? ""} onChange={(e) => setProjId(Number(e.target.value))}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.environment})</option>)}
          </select>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Project Ingestion Tokens">
          <Panel className="p-4">
            <div className="flex gap-2">
              <input className={`${inputCls} flex-1`} value={tokName} onChange={(e) => setTokName(e.target.value)} placeholder="Token name" />
              <Button kind="primary" onClick={createToken}><KeyRound size={14} /> Generate token</Button>
            </div>
            {revealedToken && (
              <div className="mt-3 rounded border border-ok/40 bg-ok/10 p-3 text-xs">
                <p className="font-semibold text-ok">Copy your token now (shown once):</p>
                <code className="mt-1 block break-all font-mono text-ink">{revealedToken}</code>
              </div>
            )}
            <ul className="mt-4 divide-y divide-rule text-sm">
              {(tokens ?? []).map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-2 py-2">
                  <div>
                    <p className="font-medium">{t.name} <span className="font-mono text-xs text-mute">({t.token_prefix}...)</span></p>
                    <p className="text-xs text-faint">{t.revoked_at ? "Revoked" : t.last_used_at ? `Last used ${t.last_used_at}` : "Active, unused"}</p>
                  </div>
                  {!t.revoked_at && (
                    <div className="flex gap-1.5">
                      <Button onClick={() => rotateToken(t.id)}><RefreshCw size={12} /> Rotate</Button>
                      <Button onClick={() => revokeToken(t.id)}><Trash2 size={12} /> Revoke</Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
        </Section>

        <Section title="External Observability Connections">
          <Panel className="p-4">
            <IntegrationForm projectId={activeProj} onSaved={refInt} />
            <ul className="mt-4 divide-y divide-rule text-sm">
              {(integrations ?? []).map((i) => (
                <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <p className="font-medium">{i.name} <span className="text-xs text-mute">({i.kind})</span></p>
                    <p className="text-xs text-faint">{humanize(i.last_status)}{i.last_checked_at ? `, last read ${ago(i.last_checked_at)}` : ""}</p>
                    {i.last_error && <p className={`break-words text-xs ${i.last_status === "error" ? "text-bad" : "text-warn"}`}>{i.last_error}</p>}
                  </div>
                  <div className="flex shrink-0 gap-1.5">
                    <Button onClick={() => testInt(i.id)}>Read now</Button>
                    <Button onClick={() => removeInt(i)} aria-label={`Remove ${i.name}`}><Trash2 size={12} /></Button>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </Section>
      </div>

      <Section title="Quick Instrumentation Snippets" className="mt-6">
        <Panel className="p-4 text-xs">
          <p className="mb-2 text-mute">Send real metrics, logs, traces, or GitHub Actions deployments using <code className="text-ink">X-Ingestion-Token</code>:</p>
          <pre className="overflow-x-auto rounded bg-navy-950 p-3 font-mono text-ink">{`curl -X POST ${API_ORIGIN || window.location.origin}/api/ingest/metrics \\
  -H "X-Ingestion-Token: <YOUR_TOKEN>" \\
  -H "Content-Type: application/json" \\
  -d '{"metrics":[{"service_name":"checkout-api","cpu":42.1,"memory":61.5,"latency_ms":120,"error_rate":0.4}]}'`}</pre>
        </Panel>
      </Section>
    </>
  );
}
