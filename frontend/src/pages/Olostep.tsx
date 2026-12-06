import { ExternalLink, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button, Empty, ErrorNote, inputCls, KV, PageHeader, Panel, Section, SourceTag, StatusText } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { errorMessage, get, post } from "../services/api";
import type { Research } from "../types";
import { ago, humanize } from "../utils/format";

interface OStatus {
  configured: boolean; research_enabled: boolean; calls_by_status: Record<string, number>; credits_consumed_recorded: number;
  last_success: { operation: string; at: string } | null; last_error: { operation: string; at: string; error: string } | null;
}
type Mode = "search" | "scrape" | "answer";
interface Link { url: string; title: string; description: string; credibility: string }

export default function Olostep() {
  const status = usePoll(() => get<OStatus>("/olostep/status"), 10000);
  const history = usePoll(() => get<Research[]>("/olostep/research", { limit: 60 }), 8000);
  const [mode, setMode] = useState<Mode>("search");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [result, setResult] = useState<{ mode: Mode; data: Record<string, unknown> } | null>(null);
  const s = status.data;

  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!input.trim()) return;
    setBusy(true); setErr(null);
    try {
      const body = mode === "search" ? { query: input } : mode === "scrape" ? { url: input } : { task: input };
      setResult({ mode, data: await post<Record<string, unknown>>(`/olostep/${mode}`, body) });
      history.refresh(); status.refresh();
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="Olostep intelligence"
        intro="Web research the investigation agent runs against public documentation. Each call uses Olostep credits; the API key stays on the server." />
      <ErrorNote error={status.error} />
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Section title="Ask Olostep directly" aside={<SourceTag source="olostep" />}>
            <Panel className="p-4">
              <form onSubmit={submit} className="flex flex-col gap-3">
                <div className="flex gap-1" role="tablist" aria-label="Operation">
                  {(["search", "scrape", "answer"] as Mode[]).map((m) => (
                    <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                      className={`rounded-md px-3 py-1 text-sm ${mode === m ? "bg-navy-700 text-ink" : "text-mute hover:text-ink"}`}>
                      {m === "search" ? "Search the web" : m === "scrape" ? "Read a page" : "Get an answer"}
                    </button>
                  ))}
                </div>
                <div className="flex gap-2">
                  <label htmlFor="olq" className="sr-only">Query</label>
                  <input id="olq" className={inputCls} value={input} onChange={(e) => setInput(e.target.value)}
                    placeholder={mode === "search" ? "sqlalchemy QueuePool limit reached timeout" : mode === "scrape" ? "https://docs.sqlalchemy.org/en/20/core/pooling.html" : "What causes PostgreSQL 'too many clients already'?"} />
                  <Button kind="primary" type="submit" disabled={busy || !s?.configured}><Search size={15} />{busy ? "Running" : "Run"}</Button>
                </div>
                {!s?.configured && s && <p className="text-xs text-warn">Set OLOSTEP_API_KEY in backend/.env to enable research.</p>}
              </form>
              <ErrorNote error={err} />
              {result && <ResultView r={result} />}
            </Panel>
          </Section>
          <Section title="Research history" aside={<span className="text-xs text-mute">Every call the platform made, including skipped and failed ones</span>}>
            {history.data?.length ? (
              <Panel className="divide-y divide-rule">
                {history.data.map((r) => (
                  <details key={r.id} className="group px-4 py-2.5">
                    <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2">
                      <span className="min-w-0 text-sm"><span className="mr-2 text-faint">{humanize(r.operation)}</span>{r.query}</span>
                      <span className="flex items-center gap-3 text-xs text-mute">
                        {r.incident_id && <span>Incident #{r.incident_id}</span>}
                        {r.latency_ms != null && <span>{Math.round(r.latency_ms)} ms</span>}
                        <span>{ago(r.created_at)}</span>
                        <StatusText status={r.status === "success" ? "completed" : r.status === "error" ? "failed" : r.status} />
                      </span>
                    </summary>
                    <div className="mt-2 text-xs text-mute">
                      {r.error && <p className="text-[#F8B4B2]">{r.error}</p>}
                      {r.summary && <p>{r.summary}</p>}
                      {r.urls?.length > 0 && <ul className="mt-1 flex flex-col gap-0.5">{r.urls.slice(0, 8).map((u, i) => {
                        const url = typeof u === "string" ? u : u.url;
                        return <li key={i}><a className="text-info hover:underline" href={url} target="_blank" rel="noreferrer noopener">{typeof u === "string" ? u : u.title || u.url}</a></li>;
                      })}</ul>}
                      {r.content_excerpt && <p className="mt-1 line-clamp-6 whitespace-pre-wrap">{r.content_excerpt}</p>}
                    </div>
                  </details>
                ))}
              </Panel>
            ) : <Empty title="No Olostep calls yet">Research runs automatically during investigations, or ask a question above.</Empty>}
          </Section>
        </div>
        <Section title="Connection">
          <Panel className="p-4">
            {s ? <KV rows={[
              ["Status", <StatusText status={s.configured ? "configured" : "not_configured"} />],
              ["Auto research", s.research_enabled ? "On during investigations" : "Off"],
              ["Calls", Object.entries(s.calls_by_status).map(([k, v]) => `${v} ${k.replace("_", " ")}`).join(", ") || "None"],
              ["Credits used", s.credits_consumed_recorded],
              ["Last success", s.last_success ? `${humanize(s.last_success.operation)}, ${ago(s.last_success.at)}` : "—"],
              ["Last error", s.last_error ? <span className="text-[#F8B4B2]">{s.last_error.error}</span> : "—"],
            ]} /> : null}
            <p className="mt-3 text-xs text-faint">Sources are rated by domain: official vendor docs rank above community answers. A matching article never counts as proof of an internal cause.</p>
          </Panel>
        </Section>
      </div>
    </>
  );
}

function ResultView({ r }: { r: { mode: Mode; data: Record<string, unknown> } }) {
  const d = r.data;
  if (r.mode === "search") {
    const links = (d.links as Link[]) ?? [];
    return (
      <ul className="mt-4 flex flex-col gap-3">
        {links.length ? links.map((l) => (
          <li key={l.url} className="text-sm">
            <a href={l.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 font-medium text-info hover:underline">{l.title || l.url}<ExternalLink size={12} /></a>
            <span className="ml-2 text-xs text-faint">{humanize(l.credibility)} source</span>
            <p className="text-xs text-mute">{l.description}</p>
          </li>
        )) : <li className="text-sm text-mute">No results.</li>}
      </ul>
    );
  }
  if (r.mode === "scrape") {
    return (
      <div className="mt-4 text-sm">
        <p className="text-xs text-mute">HTTP {String(d.status_code ?? "—")}, {String(d.credits_consumed ?? "?")} credit(s){d.size_exceeded ? ", large page fetched from hosted URL" : ""}</p>
        <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-navy-950 p-3 text-xs text-mute">{String(d.markdown ?? "")}</pre>
      </div>
    );
  }
  return (
    <div className="mt-4 text-sm">
      {d.fully_not_found ? <p className="text-warn">Olostep could not find an answer (NOT_FOUND). That is a valid result, not an error.</p> : null}
      <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-navy-950 p-3 text-xs">{JSON.stringify(d.answer, null, 2)}</pre>
      {(d.sources as string[])?.length > 0 && <ul className="mt-2 text-xs">{(d.sources as string[]).map((u) => <li key={u}><a href={u} className="text-info hover:underline" target="_blank" rel="noreferrer noopener">{u}</a></li>)}</ul>}
    </div>
  );
}
