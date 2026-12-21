import { BookOpen, RefreshCw, Search, Sparkles } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import ActionCard from "../components/ActionCard";
import StageTrack from "../components/StageTrack";
import { Button, Empty, ErrorNote, Loading, PageHeader, Panel, Section, SeverityBadge, SourceTag } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { errorMessage, get, operatorName, post } from "../services/api";
import type { Evidence, Hypothesis, Incident, IncidentDetail } from "../types";
import { ago, humanize, pct } from "../utils/format";

const LOG_SOURCE: Record<string, string> = { loki: "Loki", elasticsearch: "Elasticsearch", kubernetes_event: "Kubernetes event" };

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

      <div className="flex min-w-0 flex-col gap-6">
          <Section title="Findings" aside={rep && (rep.llm_used ? <SourceTag source="llm" label={`Written by ${rep.llm_model}`} /> : <SourceTag source="ml" label="Deterministic report" />)}>
            {rep ? (
              <Panel className="p-4">
                <p className="text-sm leading-relaxed">{rep.summary}</p>
                {rep.root_cause && <p className="mt-3 text-sm"><span className="text-mute">Most likely cause: </span><strong>{rep.root_cause}</strong> ({pct(rep.confidence)} confidence)</p>}
                <p className="mt-2 text-xs text-faint">Confidence reflects how much independent evidence (metric changes, new log messages, releases, Kubernetes state) points at this service and not another. It is not a probability, and external articles never raise it on their own.</p>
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
                            : e.kind === "kubernetes" ? <SourceTag source="real" label="Kubernetes" />
                            : e.kind === "log" ? <SourceTag source="logs" label={LOG_SOURCE[String(e.data?.source)]} /> : null}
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
