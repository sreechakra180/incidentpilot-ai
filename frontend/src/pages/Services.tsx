import { Dot, Loading, PageHeader, Panel, SourceTag } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";

interface Svc {
  id: number; name: string; display_name: string; kind: string; environment: string;
  version: string; replicas: number; status: string; is_simulated: boolean; open_incidents: number;
  latest_metrics: { cpu: number | null; memory: number | null; latency_ms: number | null; error_rate: number | null } | null;
}

export default function ServicesPage() {
  const { data, loading } = usePoll(() => get<Svc[]>("/services"), 5000);
  if (loading && !data) return <Loading />;
  return (
    <>
      <PageHeader title="Service Management" intro="Monitored application services, replicas, versions, and telemetry sources." />
      <Panel className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-rule text-xs text-mute">
            <tr>
              <th className="px-4 py-2.5">Service</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Env</th>
              <th className="px-4 py-2.5">Version</th>
              <th className="px-4 py-2.5">Replicas</th>
              <th className="px-4 py-2.5">CPU / Mem</th>
              <th className="px-4 py-2.5">Latency / Err</th>
              <th className="px-4 py-2.5">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {(data ?? []).map((s) => (
              <tr key={s.id}>
                <td className="px-4 py-2.5 font-medium">{s.display_name}<div className="text-xs text-faint">{s.name}</div></td>
                <td className="px-4 py-2.5"><span className="inline-flex items-center gap-1.5"><Dot status={s.status} /> {s.status}</span></td>
                <td className="px-4 py-2.5 text-mute">{s.environment}</td>
                <td className="px-4 py-2.5 font-mono text-xs">{s.version}</td>
                <td className="px-4 py-2.5">{s.replicas}</td>
                <td className="px-4 py-2.5 text-xs text-mute">{s.latest_metrics?.cpu?.toFixed(1) ?? "—"}% / {s.latest_metrics?.memory?.toFixed(1) ?? "—"}%</td>
                <td className="px-4 py-2.5 text-xs text-mute">{s.latest_metrics?.latency_ms?.toFixed(0) ?? "—"} ms / {s.latest_metrics?.error_rate?.toFixed(2) ?? "—"}%</td>
                <td className="px-4 py-2.5"><SourceTag source={s.is_simulated ? "simulated" : "real"} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}
