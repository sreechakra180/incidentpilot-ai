import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import IncidentStrip from "../components/IncidentStrip";
import ScenarioControls from "../components/ScenarioControls";
import { Dot, Empty, ErrorNote, Loading, PageHeader, Panel, Section, SourceTag, Stat, type Source } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Incident } from "../types";
import { duration } from "../utils/format";

interface Overview {
  services: { total: number; by_status: Record<string, number>; simulated: number; real: number };
  incidents: { open: number; critical_open: number; resolved: number; mttr_seconds: number | null; recent: Incident[] };
  anomalies: { last_hour: number; physical_last_hour: number; timeline: { minute: string; count: number }[] };
  remediation: { awaiting_approval: number };
  olostep: { successful_research_calls: number; configured: boolean };
  physical: { assets: number; critical: number; degraded: number; missions_awaiting_approval: number; cooling_fault_active: boolean };
  data_sources: { name: string; type: string; status: string }[];
}
const TYPE_SOURCE: Record<string, Source> = { simulated: "simulated", real: "real", ml: "ml", external: "olostep" };

export default function OverviewPage() {
  const { data, error, loading } = usePoll(() => get<Overview>("/dashboard/overview"), 5000);
  if (loading && !data) return <Loading />;
  const o = data;
  const open = (o?.incidents.recent ?? []).filter((i) => !["resolved", "closed"].includes(i.status));
  return (
    <>
      <PageHeader title="Overview" intro="Live state of monitored services, open incidents and work waiting on a human." />
      <ErrorNote error={error} />
      {o && (
        <>
          <Panel className="mb-6 grid grid-cols-2 divide-rule sm:grid-cols-3 lg:grid-cols-6 lg:divide-x">
            <Stat label="Open incidents" value={o.incidents.open} tone={o.incidents.open ? "bad" : "ok"} note={`${o.incidents.critical_open} critical`} />
            <Stat label="Waiting for your approval" value={o.remediation.awaiting_approval + o.physical.missions_awaiting_approval}
              tone={o.remediation.awaiting_approval + o.physical.missions_awaiting_approval ? "pager" : undefined}
              note={`${o.remediation.awaiting_approval} remediations, ${o.physical.missions_awaiting_approval} inspections`} />
            <Stat label="Anomalies, last hour" value={o.anomalies.last_hour} note={`${o.anomalies.physical_last_hour} physical`} />
            <Stat label="Mean time to resolve" value={duration(o.incidents.mttr_seconds)} note={`${o.incidents.resolved} resolved incidents`} />
            <Stat label="Services" value={o.services.total} note={`${o.services.by_status.degraded ?? 0} degraded, ${o.services.by_status.down ?? 0} down`} />
            <Stat label="Physical assets" value={o.physical.assets} tone={o.physical.critical ? "bad" : undefined} note={`${o.physical.critical} critical`} />
          </Panel>

          <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
            <div className="flex min-w-0 flex-col gap-6">
              <Section title="Active incidents" aside={<Link className="text-xs text-mute hover:text-ink" to="/incidents">All incidents</Link>}>
                {open.length ? <div className="flex flex-col gap-2">{open.map((i) => <IncidentStrip key={i.id} inc={i} />)}</div>
                  : <Empty title="No open incidents">Inject a fault below to watch detection, investigation and remediation run end to end.</Empty>}
              </Section>
              <Section title="Anomalies per minute, last hour" aside={<SourceTag source="ml" />}>
                <Panel className="p-3">
                  {o.anomalies.timeline.length ? (
                    <ResponsiveContainer width="100%" height={170}>
                      <BarChart data={o.anomalies.timeline} margin={{ top: 4, right: 4, bottom: 0, left: -20 }}>
                        <CartesianGrid stroke="#1D3150" strokeDasharray="2 4" vertical={false} />
                        <XAxis dataKey="minute" tickFormatter={(v: string) => v.slice(11)} stroke="#5A6E89" fontSize={11} tickLine={false} minTickGap={30} />
                        <YAxis stroke="#5A6E89" fontSize={11} allowDecimals={false} tickLine={false} axisLine={false} />
                        <Tooltip contentStyle={{ background: "#0A1628", border: "1px solid #1D3150", fontSize: 12 }} cursor={{ fill: "#152A47" }} />
                        <Bar dataKey="count" name="Anomalies" fill="#EF5F5B" radius={[2, 2, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  ) : <p className="py-10 text-center text-sm text-mute">No anomalies detected in the last hour.</p>}
                </Panel>
              </Section>
            </div>
            <div className="flex flex-col gap-6">
              <ScenarioControls />
              <Section title="Data sources">
                <Panel>
                  <ul className="divide-y divide-rule">
                    {o.data_sources.map((d) => (
                      <li key={d.name} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                        <span className="flex min-w-0 items-center gap-2"><Dot status={d.status.includes("not_configured") || d.status === "off" ? "not_configured" : "running"} />
                          <span className="truncate" title={d.name}>{d.name}</span></span>
                        <span className="flex shrink-0 items-center gap-2">
                          <span className="text-xs text-faint">{d.status.replace(/_/g, " ")}</span>
                          {d.name.startsWith("Cyberwave") ? <SourceTag source="cyberwave" label="Cyberwave" />
                            : d.name.startsWith("Prometheus") ? <SourceTag source="prometheus" />
                            : d.name.startsWith("LLM") ? <SourceTag source="llm" label="LLM" />
                            : <SourceTag source={TYPE_SOURCE[d.type] ?? "simulated"} label={d.type === "external" ? "External" : undefined} />}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Panel>
              </Section>
            </div>
          </div>
        </>
      )}
    </>
  );
}
