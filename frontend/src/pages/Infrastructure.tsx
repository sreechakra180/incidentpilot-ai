import { useState } from "react";
import MetricChart from "../components/MetricChart";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Section, SourceTag, StatusText } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { MetricPoint, ServiceRow } from "../types";
import { num } from "../utils/format";

const FEATURES: [keyof MetricPoint, string, string][] = [
  ["cpu", "CPU", "%"], ["memory", "Memory", "%"], ["latency_ms", "Latency", " ms"], ["error_rate", "Error rate", "%"],
  ["db_connections", "DB connections", ""], ["network", "Network", " MB/s"], ["disk", "Disk", "%"],
];

export default function Infrastructure() {
  const svcs = usePoll(() => get<ServiceRow[]>("/services"), 5000);
  const software = (svcs.data ?? []).filter((s) => s.kind !== "facility");
  const [sel, setSel] = useState<string | null>(null);
  const [minutes, setMinutes] = useState(30);
  const current = sel ?? software[0]?.name ?? null;
  const metrics = usePoll<{ series: Record<string, MetricPoint[]> }>(
    () => (current ? get("/metrics", { service: current, minutes }) : Promise.resolve({ series: {} })), 5000, [current, minutes]);
  const svc = software.find((s) => s.name === current);
  const series = (current && metrics.data?.series[current]) || [];

  return (
    <>
      <PageHeader title="Infrastructure monitoring"
        intro="Per-service telemetry scored by the anomaly model each tick. Red points are samples the model flagged." />
      <ErrorNote error={svcs.error || metrics.error} />
      {svcs.loading && !svcs.data ? <Loading /> : (
        <div className="grid gap-6 lg:grid-cols-[19rem_1fr]">
          <Section title="Services">
            <Panel>
              <ul className="divide-y divide-rule">
                {software.map((s) => (
                  <li key={s.name}>
                    <button onClick={() => setSel(s.name)} aria-pressed={s.name === current}
                      className={`w-full px-3 py-2.5 text-left hover:bg-navy-700 ${s.name === current ? "bg-navy-700" : ""}`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-medium">{s.display_name}</span>
                        <StatusText status={s.status} />
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2 text-xs text-mute">
                        <span>v{s.version}, {s.replicas} replica{s.replicas === 1 ? "" : "s"}</span>
                        <SourceTag source={s.is_simulated ? "simulated" : "real"} />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          </Section>
          <div className="min-w-0">
            {svc ? (
              <>
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold">{svc.display_name}</h2>
                    <p className="text-xs text-mute">
                      {svc.is_simulated ? "Simulated demo service" : "This backend's own host, measured with psutil"}
                      {svc.dependencies.length ? `. Depends on ${svc.dependencies.join(", ")}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <SourceTag source={svc.is_simulated ? "simulated" : "real"} />
                    <SourceTag source="ml" label={svc.model.trained ? `Model: ${svc.model.source?.replace(/_/g, " ")}` : "Model training"} />
                    <label className="sr-only" htmlFor="win">Window</label>
                    <select id="win" value={minutes} onChange={(e) => setMinutes(+e.target.value)}
                      className="rounded-md border border-rule bg-navy-950 px-2 py-1 text-sm">
                      {[15, 30, 60, 180].map((m) => <option key={m} value={m}>Last {m} min</option>)}
                    </select>
                  </div>
                </div>
                {!series.length ? <Empty title="No samples yet">The monitoring loop records a sample every few seconds.</Empty> : (
                  <div className="grid gap-4 md:grid-cols-2">
                    {FEATURES.filter(([k]) => series.some((p) => p[k] != null)).map(([k, label, unit]) => (
                      <Panel key={k} className="p-3" simulated={svc.is_simulated}>
                        <div className="mb-1 flex items-baseline justify-between">
                          <h3 className="text-sm font-medium">{label}</h3>
                          <span className="text-sm text-mute">{num(series.at(-1)?.[k] as number)}{unit}</span>
                        </div>
                        <MetricChart data={series as unknown as Record<string, unknown>[]} lines={[{ key: k, label }]} unit={unit.trim() === "%" ? "%" : undefined} height={150} anomalyKey="anomaly" />
                      </Panel>
                    ))}
                  </div>
                )}
              </>
            ) : <Empty title="No services registered" />}
          </div>
        </div>
      )}
    </>
  );
}
