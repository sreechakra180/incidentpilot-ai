import { Activity, Cpu, Database, HardDrive, Network, Timer } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  ChartCard,
  ConnectionStatus,
  EmptyState,
  ErrorNote,
  Loading,
  MetricCard,
  PageHeader,
  Panel,
  Section,
  SeverityBadge,
} from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import { ago, fmtTime } from "../utils/format";

interface AppDetail {
  application: {
    id: number;
    name: string;
    connection_type: string;
    environment: string;
    runtime: string;
    status: string;
    last_heartbeat_at: string | null;
    last_latency_ms: number | null;
    last_error: string | null;
  };
  agent: {
    agent_id: string;
    hostname: string;
    os_platform: string;
    monitored_processes: { name?: string; running?: boolean; pid?: number | null }[];
  } | null;
  summary: {
    sample_count: number;
    avg_latency_ms: number | null;
    p95_latency_ms: number | null;
    error_logs: number;
    latest_metrics: {
      cpu: number | null;
      memory: number | null;
      disk: number | null;
      network: number | null;
      latency_ms: number | null;
      error_rate: number | null;
      db_connections: number | null;
    } | null;
  };
  metrics: {
    timestamp: string;
    cpu: number | null;
    memory: number | null;
    latency_ms: number | null;
    error_rate: number | null;
  }[];
  logs: { id: number; timestamp: string; level: string; message: string }[];
  incidents: { id: number; key: string; title: string; severity: string; status: string }[];
}

export default function AppMonitorPage() {
  const { appId } = useParams();
  const { data, error, loading } = usePoll(() => get<AppDetail>(`/apps/${appId}`), 5000, [appId]);

  if (loading && !data) return <Loading />;

  const app = data?.application;
  const lat = data?.summary.latest_metrics;

  return (
    <>
      <PageHeader
        title={app ? app.name : "Application Monitor"}
        intro={
          app ? (
            <span className="inline-flex flex-wrap items-center gap-2">
              <span className="rounded border border-rule bg-navy-800 px-2 py-0.5 text-xs text-ink">{app.environment}</span>
              <span className="text-xs text-mute">{app.runtime} · {app.connection_type}</span>
              <ConnectionStatus status={app.status} />
              <span className="text-xs text-faint">
                {app.last_heartbeat_at ? `Last heartbeat ${ago(app.last_heartbeat_at)}` : "No heartbeat yet"}
              </span>
            </span>
          ) : (
            ""
          )
        }
        actions={
          <Link to="/connections" className="text-xs text-cyan hover:underline">
            ← Back to Applications
          </Link>
        }
      />
      <ErrorNote error={error} />

      {data && app && (
        <>
          <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <MetricCard
              label="CPU utilization"
              icon={Cpu}
              value={lat?.cpu != null ? `${lat.cpu.toFixed(1)}%` : "—"}
              note="Host / process CPU"
            />
            <MetricCard
              label="Memory utilization"
              icon={Activity}
              value={lat?.memory != null ? `${lat.memory.toFixed(1)}%` : "—"}
              note="Resident memory"
            />
            <MetricCard
              label="Disk usage"
              icon={HardDrive}
              value={lat?.disk != null ? `${lat.disk.toFixed(1)}%` : "—"}
              note="Volume utilization"
            />
            <MetricCard
              label="Network traffic"
              icon={Network}
              value={lat?.network != null ? `${lat.network.toFixed(1)} MB/s` : "—"}
              note={data.agent ? data.agent.hostname : "Interface I/O"}
            />
            <MetricCard
              label="Request latency"
              icon={Timer}
              value={data.summary.avg_latency_ms != null ? `${data.summary.avg_latency_ms} ms` : "—"}
              note={data.summary.p95_latency_ms != null ? `P95 ${data.summary.p95_latency_ms} ms` : `${data.summary.sample_count} samples`}
            />
            <MetricCard
              label="Error rate"
              icon={Database}
              value={lat?.error_rate != null ? `${lat.error_rate.toFixed(2)}%` : "—"}
              tone={(lat?.error_rate ?? 0) > 2 ? "bad" : undefined}
              note={`${data.summary.error_logs} error logs`}
            />
          </div>

          {data.metrics.length === 0 ? (
            <div className="mb-6">
              <EmptyState
                icon={Activity}
                title="Awaiting real telemetry"
                description="No telemetry samples have arrived for this application yet. Start your local agent or verify your public endpoint."
                action={
                  <Link to="/connections" className="text-sm font-medium text-cyan hover:underline">
                    Open Connection Settings
                  </Link>
                }
              />
            </div>
          ) : (
            <div className="mb-6 grid gap-4 lg:grid-cols-2">
              <ChartCard title="CPU & Memory History" subtitle="Real-time host and process utilization">
                <ResponsiveContainer width="100%" height={220}>
                  <AreaChart data={data.metrics}>
                    <CartesianGrid stroke="#24354C" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="timestamp" tickFormatter={(v: string) => fmtTime(v)} stroke="#64748B" fontSize={11} />
                    <YAxis stroke="#64748B" fontSize={11} domain={[0, 100]} />
                    <Tooltip labelFormatter={(v) => `${fmtTime(String(v))} IST`} contentStyle={{ background: "#111D30", border: "1px solid #24354C", fontSize: 12 }} />
                    <Area type="monotone" dataKey="cpu" name="CPU %" stroke="#35D6E8" fill="#35D6E822" />
                    <Area type="monotone" dataKey="memory" name="Memory %" stroke="#39C98A" fill="#39C98A22" />
                  </AreaChart>
                </ResponsiveContainer>
              </ChartCard>

              <ChartCard title="Request Latency & Error Rate" subtitle="Measured endpoint & runtime performance">
                <ResponsiveContainer width="100%" height={220}>
                  <LineChart data={data.metrics}>
                    <CartesianGrid stroke="#24354C" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="timestamp" tickFormatter={(v: string) => fmtTime(v)} stroke="#64748B" fontSize={11} />
                    <YAxis stroke="#64748B" fontSize={11} />
                    <Tooltip labelFormatter={(v) => `${fmtTime(String(v))} IST`} contentStyle={{ background: "#111D30", border: "1px solid #24354C", fontSize: 12 }} />
                    <Line type="monotone" dataKey="latency_ms" name="Latency ms" stroke="#FFB84D" dot={false} />
                    <Line type="monotone" dataKey="error_rate" name="Error %" stroke="#F16C75" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <Section title="Application Logs">
              <Panel className="max-h-80 overflow-y-auto p-3 text-xs">
                {data.logs.length === 0 ? (
                  <p className="py-8 text-center text-mute">No logs received yet.</p>
                ) : (
                  <ul className="divide-y divide-rule">
                    {data.logs.map((l) => (
                      <li key={l.id} className="py-2">
                        <span className={l.level === "ERROR" || l.level === "FATAL" ? "font-semibold text-bad" : "text-mute"}>
                          [{l.level}]
                        </span>{" "}
                        <span className="font-mono text-ink break-words">{l.message}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Section>

            <Section title="Active Incidents & Process Health">
              <Panel className="p-4 text-xs">
                {data.agent && data.agent.monitored_processes.length > 0 && (
                  <div className="mb-4 border-b border-rule pb-3">
                    <p className="mb-2 font-medium text-mute">Monitored Processes ({data.agent.os_platform})</p>
                    <div className="flex flex-wrap gap-2">
                      {data.agent.monitored_processes.map((p, idx) => (
                        <span key={idx} className="rounded border border-rule bg-navy-950 px-2.5 py-1 text-ink">
                          {p.name || "process"} · {p.running ? "running" : "stopped"}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {data.incidents.length === 0 ? (
                  <p className="py-6 text-center text-mute">No active incidents for this application.</p>
                ) : (
                  <ul className="divide-y divide-rule">
                    {data.incidents.map((inc) => (
                      <li key={inc.id} className="flex items-center justify-between gap-2 py-2.5">
                        <Link to={`/investigation/${inc.id}`} className="font-medium text-ink hover:text-cyan">
                          {inc.title}
                        </Link>
                        <SeverityBadge severity={inc.severity} />
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Section>
          </div>
        </>
      )}
    </>
  );
}
