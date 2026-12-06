import { useState } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Section, SeverityBadge, StatusText } from "../../components/ui";
import StageTrack from "../../components/StageTrack";
import { usePoll } from "../../hooks/usePoll";
import { get } from "../../services/api";
import type { Incident } from "../../types";
import { ago } from "../../utils/format";
import { IncidentInvestigation } from "../Investigation";

interface PhysIncident extends Incident {
  assets: { asset_key: string; name: string; status: string }[]; hosted_services: string[];
  related_software_incidents: Incident[]; inspection_missions: { id: number; status: string; mode: string }[];
}

export default function PhysicalInvestigation() {
  const { data, error, loading } = usePoll(() => get<PhysIncident[]>("/physical/incidents"), 6000);
  const [sel, setSel] = useState<number | null>(null);
  const current = data?.find((i) => i.id === sel) ?? data?.[0];
  return (
    <>
      <PageHeader title="Physical incident investigation"
        intro="Environmental incidents, the software services running on the affected racks, and incidents those services raised around the same time." />
      <ErrorNote error={error} />
      {loading && !data ? <Loading /> : !data?.length ? <Empty title="No physical incidents">Inject the rack overheating fault from Physical infrastructure.</Empty> : (
        <div className="flex flex-col gap-6">
          <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
            {data.map((i) => (
              <button key={i.id} onClick={() => setSel(i.id)} aria-pressed={current?.id === i.id}
                className={`strip rounded-md border bg-navy-800 p-3 text-left ${current?.id === i.id ? "border-pager" : "border-rule hover:border-mute"} border-l-bad`}>
                <div className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{i.key}</span><SeverityBadge severity={i.severity} /></div>
                <p className="mt-1 line-clamp-2 text-sm">{i.title}</p>
                <div className="mt-2"><StageTrack status={i.status} compact /></div>
              </button>
            ))}
          </div>
          {current && (
            <>
              <div className="grid gap-4 lg:grid-cols-3">
                <Section title="Affected assets">
                  <Panel className="divide-y divide-rule">{current.assets.map((a) => (
                    <div key={a.asset_key} className="flex items-center justify-between px-3 py-2 text-sm"><span>{a.name}</span><StatusText status={a.status} /></div>))}</Panel>
                </Section>
                <Section title="Software on these racks">
                  <Panel className="p-3 text-sm">
                    <p>{current.hosted_services.join(", ") || "None"}</p>
                    <p className="mt-2 text-xs text-mute">Related software incidents:</p>
                    {current.related_software_incidents.length ? (
                      <ul className="mt-1 flex flex-col gap-1">{current.related_software_incidents.map((r) => (
                        <li key={r.id} className="text-xs"><Link className="text-info hover:underline" to={`/investigation/${r.id}`}>{r.key}</Link> {r.title} ({ago(r.detected_at)})</li>))}</ul>
                    ) : <p className="text-xs text-faint">None in the same time window.</p>}
                    <p className="mt-2 text-xs text-faint">Time overlap suggests a link but does not prove one; the investigation weighs the evidence.</p>
                  </Panel>
                </Section>
                <Section title="Robot inspections">
                  <Panel className="p-3 text-sm">
                    {current.inspection_missions.length ? current.inspection_missions.map((m) => (
                      <div key={m.id} className="flex items-center justify-between py-1"><Link to="/physical/inspection" className="hover:underline">Mission #{m.id} ({m.mode})</Link><StatusText status={m.status} /></div>
                    )) : <p className="text-xs text-mute">None yet. <Link to="/physical/inspection" className="text-info hover:underline">Plan one</Link>.</p>}
                  </Panel>
                </Section>
              </div>
              <IncidentInvestigation id={String(current.id)} />
            </>
          )}
        </div>
      )}
    </>
  );
}
