import { BookOpen, FileSearch, RefreshCw, Search, Sparkles } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import ActionCard from "../components/ActionCard";
import StageTrack from "../components/StageTrack";
import { Button, Empty, ErrorNote, KV, Loading, PageHeader, Panel, Section, SeverityBadge, SourceTag, StatusText } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { errorMessage, get, operatorName, post } from "../services/api";
import type { Evidence, Hypothesis, Incident, IncidentDetail } from "../types";
import { ago, fmtTime, humanize, num, pct } from "../utils/format";

export default function Investigation() {
  const { id } = useParams();
  const nav = useNavigate();
  const list = usePoll(() => get<Incident[]>("/incidents", { limit: 50 }), 8000);
  const current = id ?? (list.data?.[0] ? String(list.data[0].id) : undefined);
  return (
    <>
      <PageHeader title="AI investigation"
        intro="What the agents found, kept in four separate kinds: confirmed evidence, hypotheses, external documentation and recommended actions." />
      <ErrorNote error={list.error} />
      <div className="grid gap-6 xl:grid-cols-[17rem_1fr]">
        <nav aria-label="Incidents" className="hidden xl:block">
          <Panel>
            <ul className="max-h-[75vh] divide-y divide-rule overflow-y-auto">
              {(list.data ?? []).map((i) => (
                <li key={i.id}>
                  <button onClick={() => nav(`/investigation/${i.id}`)} aria-current={String(i.id) === current ? "page" : undefined}
                    className={`w-full px-3 py-2 text-left hover:bg-navy-700 ${String(i.id) === current ? "bg-navy-700" : ""}`}>
                    <div className="flex items-center justify-between gap-2 text-sm"><span className="font-medium">{i.key}</span><SeverityBadge severity={i.severity} /></div>
                    <p className="truncate text-xs text-mute">{i.title}</p>
                    <div className="mt-1"><StageTrack status={i.status} compact /></div>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
        </nav>
        {current ? <IncidentInvestigation id={current} /> : list.loading ? <Loading /> : <Empty title="No incidents yet">Inject a demo fault from the overview.</Empty>}
      </div>
    </>
  );
}

const CLASS_LABEL: Record<Evidence["classification"], string> = {
  confirmed_evidence: "Confirmed evidence", hypothesis: "Hypotheses", external_documentation: "External documentation",
  recommended_action: "Recommended actions",
};

export function IncidentInvestigation({ id }: { id: string }) {
  const toast = useToast();
  const { data: d, error, loading, refresh } = usePoll(() => get<IncidentDetail>(`/incidents/${id}`), 4000, [id]);
  if (loading && !d) return <Loading />;
  if (!d) return <ErrorNote error={error} />;
  const rep = d.report;
  const evById = Object.fromEntries(d.evidence.map((e) => [e.id, e]));
  const confirmed = d.evidence.filter((e) => e.classification === "confirmed_evidence");
  const external = d.evidence.filter((e) => e.classification === "external_documentation");
  const act = async (path: string, body: object, msg: string) => {
    try { await post(path, body); toast(msg, "ok"); refresh(); } catch (e) { toast(errorMessage(e), "bad"); }
  };
  const running = ["investigating"].includes(d.status) || (d.investigation_progress > 0 && d.investigation_progress < 100 && !rep);
  return (
    <div className="min-w-0">
      <ErrorNote error={error} />
      <Panel className={`strip mb-5 p-4 ${d.severity === "critical" ? "border-l-bad" : d.severity === "high" ? "border-l-[#F48A86]" : "border-l-warn"}`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs text-mute">{d.key} on {d.service}, detected {ago(d.detected_at)}</p>
            <h2 className="text-lg font-semibold">{d.title}</h2>
            <p className="mt-1 max-w-3xl text-sm text-mute">{d.description}</p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <StageTrack status={d.status} />
            <div className="flex gap-2">
              {d.is_simulated && <SourceTag source="simulated" />}
              <SeverityBadge severity={d.severity} />
            </div>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => act(`/incidents/${d.id}/investigate`, { requested_by: operatorName.get() }, "Investigation started")}>
            <RefreshCw size={14} />Re-run investigation</Button>
          <Button disabled={!rep?.hypotheses.length} onClick={() => act(`/incidents/${d.id}/research`, {}, "Olostep research started for the top hypothesis")}>
            <Search size={14} />Research top hypothesis</Button>
        </div>
      </Panel>

      <div className="grid gap-6 2xl:grid-cols-[1fr_24rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Section title="Findings" aside={rep && (rep.llm_used ? <SourceTag source="llm" label={`Written by ${rep.llm_model}`} /> : <SourceTag source="ml" label="Deterministic report" />)}>
            {rep ? (
              <Panel className="p-4">
                <p className="text-sm leading-relaxed">{rep.summary}</p>
                {rep.root_cause && <p className="mt-3 text-sm"><span className="text-mute">Most likely cause: </span><strong>{rep.root_cause}</strong> ({pct(rep.confidence)} confidence)</p>}
                <p className="mt-2 text-xs text-faint">Confidence reflects how much confirmed evidence matches the failure signature. It is not a probability, and external articles never raise it on their own.</p>
              </Panel>
            ) : <Empty title={running ? "Investigation in progress" : "No report yet"}>{running ? `Stage: ${humanize(d.current_stage)} (${d.investigation_progress}%)` : "Start an investigation to have the agents analyse this incident."}</Empty>}
          </Section>

          {rep && rep.hypotheses.length > 0 && (
            <Section title={CLASS_LABEL.hypothesis}>
              <div className="flex flex-col gap-2">{rep.hypotheses.map((h, i) => <HypothesisRow key={h.id} h={h} rank={i + 1} evById={evById} />)}</div>
            </Section>
          )}

          <Section title={CLASS_LABEL.confirmed_evidence} aside={<span className="text-xs text-mute">{confirmed.length} records</span>}>
            {confirmed.length ? (
              <Panel>
                <ul className="divide-y divide-rule">
                  {confirmed.map((e) => (
                    <li key={e.id} className="px-4 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium"><span className="mr-2 text-faint">E{e.id}</span>{e.title}</span>
                        <span className="flex gap-1.5">
                          <span className="text-xs text-faint">{humanize(e.kind)}</span>
                          {e.kind.startsWith("physical") || e.source.startsWith("physical") ? <SourceTag source="simulated" label="Simulated sensor" />
                            : e.kind === "inspection" ? <SourceTag source="cyberwave" /> : e.kind === "metric" ? <SourceTag source="ml" label="Metrics" />
                            : e.kind === "log" ? <SourceTag source="logs" /> : null}
                        </span>
                      </div>
                      <p className="mt-0.5 whitespace-pre-wrap break-words text-xs text-mute">{e.content}</p>
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : <p className="text-sm text-mute">None recorded yet.</p>}
          </Section>

          <Section title={CLASS_LABEL.external_documentation} aside={<SourceTag source="olostep" />}>
            <p className="mb-2 text-xs text-mute">Public documentation explains failure mechanisms in general. It is context, not proof of what happened here.</p>
            {external.length ? (
              <div className="flex flex-col gap-2">
                {external.map((e) => {
                  const corr = rep?.correlations.find((c) => c.source_url === e.data.url);
                  return (
                    <Panel key={e.id} className="p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <a href={String(e.data.url)} target="_blank" rel="noreferrer noopener" className="flex items-center gap-1.5 text-sm font-medium text-info hover:underline">
                          <BookOpen size={14} aria-hidden />{e.title}</a>
                        <span className="flex gap-2 text-xs">
                          <span className="text-mute">{humanize(String(e.data.credibility ?? "unknown"))} source</span>
                          {corr && <span className={corr.verdict === "supports" ? "text-ok" : corr.verdict === "does_not_support" ? "text-bad" : "text-mute"}>{humanize(corr.verdict)}</span>}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-4 text-xs text-mute">{e.content}</p>
                      {corr?.explanation && <p className="mt-1 text-xs text-faint">{corr.explanation}</p>}
                    </Panel>
                  );
                })}
              </div>
            ) : <p className="text-sm text-mute">No external documentation retrieved for this incident{rep?.notes.some((n) => n.includes("skipped")) ? " (research was skipped, see agent notes)" : ""}.</p>}
          </Section>

          <Section title={CLASS_LABEL.recommended_action} aside={<span className="text-xs text-mute">Nothing runs without your approval</span>}>
            {d.actions.length ? <div className="flex flex-col gap-2">{d.actions.map((a) => <ActionCard key={a.id} action={a} onChange={refresh} />)}</div>
              : <p className="text-sm text-mute">No actions proposed yet.</p>}
          </Section>
        </div>

        <div className="flex flex-col gap-6">
          <Section title="Agent timeline">
            <Panel className="p-3">
              <ol className="relative flex flex-col gap-3 border-l border-rule pl-4">
                {(d.stage_log ?? []).slice(-14).map((s, i) => (
                  <li key={i} className="text-xs">
                    <span className="absolute -left-[5px] mt-1 size-2.5 rounded-full border border-navy-800 bg-info" aria-hidden />
                    <p className="font-medium text-ink">{humanize(s.stage)} <span className="font-normal text-faint">{fmtTime(s.at)}</span></p>
                    <p className="text-mute">{s.message}</p>
                    <p className="text-faint">{humanize(s.agent)}</p>
                  </li>
                ))}
              </ol>
            </Panel>
          </Section>
          {d.anomalies.length > 0 && (
            <Section title="ML anomalies linked" aside={<SourceTag source="ml" />}>
              <Panel className="p-3">
                <KV rows={[
                  ["Count", d.anomalies.length],
                  ["Services", [...new Set(d.anomalies.map((a) => a.service))].join(", ")],
                  ["Peak score", num(Math.max(...d.anomalies.map((a) => a.score)), 3)],
                  ["Category", humanize(d.anomalies.at(-1)!.category)],
                  ["Top features", Object.entries(d.anomalies.at(-1)!.contributing_features).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 3).map(([f, z]) => `${f} (z ${num(z)})`).join(", ")],
                ]} />
              </Panel>
            </Section>
          )}
          {rep && rep.security_findings.length > 0 && (
            <Section title="Security review">
              <Panel className="divide-y divide-rule">
                {rep.security_findings.map((f, i) => (
                  <div key={i} className="p-3 text-xs"><p className="text-sm font-medium">{f.title}</p><p className="text-mute">{f.detail}</p></div>
                ))}
              </Panel>
            </Section>
          )}
          {rep && rep.notes.length > 0 && (
            <Section title="Agent notes">
              <Panel className="p-3"><ul className="flex list-disc flex-col gap-1 pl-4 text-xs text-mute">{rep.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></Panel>
            </Section>
          )}
          {d.verifications.length > 0 && (
            <Section title="Recovery checks">
              <Panel className="p-3 text-sm"><StatusText status={d.verifications[0].recovered ? "resolved" : "failed"} /><p className="mt-1 text-xs text-mute">{d.verifications[0].details}</p></Panel>
            </Section>
          )}
          {d.research.length > 0 && (
            <Section title="Olostep calls" aside={<FileSearch size={14} className="text-mute" />}>
              <Panel className="divide-y divide-rule">
                {d.research.slice(0, 8).map((r) => (
                  <div key={r.id} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
                    <span className="min-w-0 truncate" title={r.query}>{humanize(r.operation)}: {r.query}</span>
                    <StatusText status={r.status === "success" ? "completed" : r.status === "error" ? "failed" : r.status} />
                  </div>
                ))}
              </Panel>
            </Section>
          )}
        </div>
      </div>
    </div>
  );
}

function HypothesisRow({ h, rank, evById }: { h: Hypothesis; rank: number; evById: Record<number, Evidence> }) {
  const tone = h.confidence_label === "high" ? "bg-bad" : h.confidence_label === "medium" ? "bg-warn" : "bg-faint";
  return (
    <Panel className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold"><span className="mr-2 text-faint">#{rank}</span>{h.title}</h3>
          <p className="text-xs text-mute">{h.component} on {h.target_service}</p>
        </div>
        <div className="flex w-40 items-center gap-2" aria-label={`Confidence ${pct(h.confidence)}`}>
          <div className="h-1.5 flex-1 rounded-full bg-navy-700"><div className={`h-full rounded-full ${tone}`} style={{ width: pct(h.confidence) }} /></div>
          <span className="text-xs">{pct(h.confidence)}</span>
        </div>
      </div>
      <p className="mt-2 text-sm text-mute">{h.reasoning ?? h.description}</p>
      <p className="mt-2 text-xs"><span className="text-mute">Supported by </span>
        {h.supporting_evidence_ids.map((i) => <span key={i} title={evById[i]?.title} className="mr-1.5 rounded bg-navy-700 px-1 text-ink">E{i}</span>)}</p>
      {h.missing_signals.length > 0 && <p className="mt-1 text-xs text-faint">Not observed: {h.missing_signals.join("; ")}</p>}
      {h.external_support && <p className="mt-1 flex items-center gap-1 text-xs text-faint"><Sparkles size={12} aria-hidden />
        External sources: {h.external_support.supports} support, {h.external_support.inconclusive} inconclusive, {h.external_support.does_not_support} do not support</p>}
    </Panel>
  );
}
