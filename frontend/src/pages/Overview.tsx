import { Activity, AlertTriangle, CheckCircle2, Clock, Play, Plug, RotateCcw, Server } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import IncidentStrip from "../components/IncidentStrip";
import ScenarioControls from "../components/ScenarioControls";
import {
  Button,
  ChartCard,
  ConnectionStatus,
  Dot,
  Empty,
  EmptyState,
  ErrorNote,
  Loading,
  MetricCard,
  PageHeader,
  Panel,
  Section,
  SourceTag,
  type Source,
} from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { errorMessage, get, operatorName, post } from "../services/api";
import type { Incident, IncidentDetail } from "../types";
import { duration, fmtMinute } from "../utils/format";

interface Overview {
  services: { total: number; by_status: Record<string, number>; simulated: number; real: number };
  incidents: { open: number; critical_open: number; resolved: number; mttr_seconds: number | null; recent: Incident[] };
  anomalies: { last_hour: number; physical_last_hour: number; timeline: { minute: string; count: number }[] };
  remediation: { awaiting_approval: number };
  olostep: { successful_research_calls: number; configured: boolean };
  physical: { assets: number; critical: number; degraded: number; missions_awaiting_approval: number; cooling_fault_active: boolean };
  telemetry?: {
    avg_cpu_pct: number | null;
    avg_memory_pct: number | null;
    avg_latency_ms: number | null;
    avg_error_rate_pct: number | null;
    rack_temperature_c: number | null;
  };
  data_sources: { name: string; type: string; status: string }[];
}

interface AppSummary {
  id: number;
  name: string;
  environment: string;
  runtime: string;
  status: string;
}

const TYPE_SOURCE: Record<string, Source> = { simulated: "simulated", real: "real", ml: "ml", external: "olostep" };

const PIPELINE_STAGES = [
  "HEALTHY",
  "ANOMALY DETECTED",
  "INVESTIGATION RUNNING",
  "EXTERNAL RESEARCH",
  "ROOT CAUSE ANALYSIS",
  "AWAITING APPROVAL",
  "REMEDIATION",
  "RECOVERY VERIFIED",
] as const;

function executedStages(inc: IncidentDetail | null): Set<string> {
  if (!inc) return new Set(["HEALTHY"]);
  const s = new Set<string>(["ANOMALY DETECTED"]);
  const stages = new Set((inc.stage_log ?? []).map((x) => x.stage));
  if (["investigating", "investigated", "awaiting_approval", "remediating", "verifying", "resolved", "closed"].includes(inc.status) || stages.size > 0) {
    s.add("INVESTIGATION RUNNING");
  }
  if ((inc.research ?? []).length > 0 || stages.has("olostep_research")) s.add("EXTERNAL RESEARCH");
  if (inc.report || stages.has("root_cause") || stages.has("correlation")) s.add("ROOT CAUSE ANALYSIS");
  if (inc.status === "awaiting_approval" || (inc.actions ?? []).some((a) => a.status === "proposed")) s.add("AWAITING APPROVAL");
  if (["remediating", "verifying", "resolved", "closed"].includes(inc.status) || (inc.actions ?? []).some((a) => a.status === "executed")) {
    s.add("REMEDIATION");
  }
  if (["resolved", "closed"].includes(inc.status) || (inc.verifications ?? []).some((v) => v.recovered)) {
    s.add("RECOVERY VERIFIED");
  }
  return s;
}

export default function OverviewPage() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const { data, error, loading, refresh } = usePoll(() => get<Overview>("/dashboard/overview"), 3000);
  const { data: apps } = usePoll(() => get<AppSummary[]>("/apps"), 8000);

  const open = (data?.incidents.recent ?? []).filter((i) => !["resolved", "closed"].includes(i.status));
  const focusId = open[0]?.id ?? data?.incidents.recent[0]?.id ?? null;
  const { data: detail } = usePoll(() => (focusId ? get<IncidentDetail>(`/incidents/${focusId}`) : Promise.resolve(null)), 3000, [focusId]);

  const startDemo = async () => {
    setBusy(true);
    try {
      await post("/simulation/start-demo", { scenario: "rack_overheating", requested_by: operatorName.get() });
      toast("Demo incident started & investigation triggered.", "ok");
      refresh();
    } catch (e) {
      toast(errorMessage(e), "bad");
    } finally {
      setBusy(false);
    }
  };

  const resetDemo = async () => {
    setBusy(true);
    try {
      await post("/simulation/clear", { requested_by: operatorName.get() });
      toast("Simulated faults cleared.", "ok");
      refresh();
    } catch (e) {
      toast(errorMessage(e), "bad");
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) return <Loading />;
  const o = data;
  const reached = executedStages(detail ?? null);
  const connectedApps = apps ?? [];
  const healthyCount = o?.services.by_status.healthy ?? o?.services.by_status.running ?? 0;

  return (
    <>
      <PageHeader
        title="Welcome back"
        intro="Here's your infrastructure health at a glance."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button kind="primary" disabled={busy} onClick={startDemo}>
              <Play size={14} aria-hidden /> {busy ? "Starting..." : "Start Demo Incident"}
            </Button>
            <Button disabled={busy} onClick={resetDemo}>
              <RotateCcw size={14} aria-hidden /> Clear Faults
            </Button>
          </div>
        }
      />
      <ErrorNote error={error} />

      {o && (
        <>
          {/* Top KPI Row */}
          <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <MetricCard
              label="Monitored applications"
              icon={Plug}
              value={connectedApps.length}
              note={`${o.services.total} total services`}
              tone={connectedApps.length > 0 ? "cyan" : undefined}
            />
            <MetricCard
              label="Active incidents"
              icon={AlertTriangle}
              value={o.incidents.open}
              tone={o.incidents.open > 0 ? "bad" : "ok"}
              note={`${o.remediation.awaiting_approval} awaiting approval`}
            />
            <MetricCard
              label="Critical alerts"
              icon={Activity}
              value={o.incidents.critical_open}
              tone={o.incidents.critical_open > 0 ? "bad" : undefined}
              note={`${o.anomalies.last_hour} anomalies last hour`}
            />
            <MetricCard
              label="Healthy services"
              icon={CheckCircle2}
              value={healthyCount}
              tone={healthyCount > 0 ? "ok" : undefined}
              note={`${o.services.by_status.degraded ?? 0} degraded, ${o.services.by_status.down ?? 0} down`}
            />
            <MetricCard
              label="Mean time to resolution"
              icon={Clock}
              value={o.incidents.mttr_seconds != null ? duration(o.incidents.mttr_seconds) : "—"}
              note={`${o.incidents.resolved} resolved incidents`}
            />
          </div>

          {/* Empty Onboarding State for New Org with 0 Apps */}
          {connectedApps.length === 0 && o.incidents.open === 0 && (
            <div className="mb-6">
              <EmptyState
                icon={Server}
                title="Your infrastructure monitoring starts here."
                description="Connect your first application to let IncidentPilot detect anomalies and investigate incidents."
                action={
                  <Link to="/connections">
                    <Button kind="primary">Connect Your First Application</Button>
                  </Link>
                }
              />
            </div>
          )}

          {/* Live Workflow Pipeline */}
          <Panel className="mb-6 p-4">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-ink">
                {detail ? `Live Workflow — ${detail.key}: ${detail.title}` : "Live Workflow — System Healthy"}
              </span>
              {detail && (
                <Link className="text-cyan hover:underline" to={`/investigation/${detail.id}`}>
                  Inspect investigation →
                </Link>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {PIPELINE_STAGES.map((stage) => {
                const active = reached.has(stage);
                return (
                  <span
                    key={stage}
                    className={`rounded border px-2.5 py-1 text-[11px] font-medium ${
                      active
                        ? stage === "RECOVERY VERIFIED" || stage === "HEALTHY"
                          ? "border-ok/40 bg-ok/15 text-ok"
                          : stage === "AWAITING APPROVAL"
                            ? "border-pager/50 bg-pager/15 text-pager"
                            : "border-cyan/40 bg-cyan/15 text-cyan"
                        : "border-rule bg-navy-950/60 text-faint"
                    }`}
                  >
                    {stage}
                  </span>
                );
              })}
            </div>
          </Panel>

          {/* Main Dashboard Grid */}
          <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
            <div className="flex min-w-0 flex-col gap-6">
              <Section
                title="Active Incidents"
                aside={
                  <Link className="text-xs text-cyan hover:underline" to="/incidents">
                    View all incidents
                  </Link>
                }
              >
                {open.length ? (
                  <div className="flex flex-col gap-2">
                    {open.map((i) => (
                      <IncidentStrip key={i.id} inc={i} />
                    ))}
                  </div>
                ) : (
                  <Empty title="No open incidents">
                    Trigger a fault scenario or connect an application to observe live detection, RCA, and recovery.
                  </Empty>
                )}
              </Section>

              <ChartCard
                title="Anomaly Timeline"
                subtitle="Anomalies detected per minute over the last hour"
                aside={<SourceTag source="ml" />}
              >
                {o.anomalies.timeline.length ? (
                  <ResponsiveContainer width="100%" height={190}>
                    <BarChart data={o.anomalies.timeline} margin={{ top: 4, right: 4, bottom: 0, left: -20 }}>
                      <CartesianGrid stroke="#24354C" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="minute" tickFormatter={(v: string) => fmtMinute(v)} stroke="#64748B" fontSize={11} tickLine={false} minTickGap={30} />
                      <YAxis stroke="#64748B" fontSize={11} allowDecimals={false} tickLine={false} axisLine={false} />
                      <Tooltip labelFormatter={(v) => `${fmtMinute(String(v))} IST`} contentStyle={{ background: "#111D30", border: "1px solid #24354C", fontSize: 12 }} cursor={{ fill: "#17263A" }} />
                      <Bar dataKey="count" name="Anomalies" fill="#F16C75" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <p className="py-10 text-center text-sm text-mute">No anomalies detected in the last hour.</p>
                )}
              </ChartCard>

              {connectedApps.length > 0 && (
                <Section
                  title="Application Connection Status"
                  aside={
                    <Link className="text-xs text-cyan hover:underline" to="/connections">
                      Manage applications
                    </Link>
                  }
                >
                  <Panel>
                    <ul className="divide-y divide-rule">
                      {connectedApps.map((app) => (
                        <li key={app.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
                          <div className="min-w-0">
                            <Link to={`/apps/${app.id}`} className="font-medium text-ink hover:text-cyan">
                              {app.name}
                            </Link>
                            <p className="text-xs text-mute">
                              {app.environment} · {app.runtime}
                            </p>
                          </div>
                          <ConnectionStatus status={app.status} />
                        </li>
                      ))}
                    </ul>
                  </Panel>
                </Section>
              )}
            </div>

            <div className="flex flex-col gap-6">
              <ScenarioControls />
              <Section title="Telemetry & Data Sources">
                <Panel>
                  <ul className="divide-y divide-rule">
                    {o.data_sources.map((d) => (
                      <li key={d.name} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm">
                        <span className="flex min-w-0 items-center gap-2">
                          <Dot status={d.status.includes("not_configured") || d.status === "off" ? "not_configured" : "running"} />
                          <span className="truncate" title={d.name}>{d.name}</span>
                        </span>
                        <span className="flex shrink-0 items-center gap-2">
                          <SourceTag
                            source={
                              d.name.startsWith("Cyberwave")
                                ? "cyberwave"
                                : d.name.startsWith("Prometheus")
                                  ? "prometheus"
                                  : d.name.startsWith("LLM")
                                    ? "llm"
                                    : TYPE_SOURCE[d.type] ?? "simulated"
                            }
                          />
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
