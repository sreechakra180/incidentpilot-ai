import { Loading, PageHeader, Panel } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import { ago } from "../utils/format";

interface AuditEntry {
  id: number; timestamp: string; actor: string; action: string;
  entity_type: string; entity_id: string | null; details: Record<string, unknown>;
}

export default function AuditLogsPage() {
  const { data, loading } = usePoll(() => get<AuditEntry[]>("/audit?limit=150"), 8000);
  if (loading && !data) return <Loading />;
  return (
    <>
      <PageHeader title="Audit Logs" intro="Immutable record of authentication, detections, investigations, approvals, and remediations." />
      <Panel className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-rule text-mute">
            <tr>
              <th className="px-4 py-2.5">When</th>
              <th className="px-4 py-2.5">Actor</th>
              <th className="px-4 py-2.5">Action</th>
              <th className="px-4 py-2.5">Target</th>
              <th className="px-4 py-2.5">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {(data ?? []).map((a) => (
              <tr key={a.id}>
                <td className="px-4 py-2 text-mute">{ago(a.timestamp)}</td>
                <td className="px-4 py-2 font-medium">{a.actor}</td>
                <td className="px-4 py-2 font-mono text-info">{a.action}</td>
                <td className="px-4 py-2">{a.entity_type} {a.entity_id ?? ""}</td>
                <td className="px-4 py-2 font-mono text-faint">{JSON.stringify(a.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}
