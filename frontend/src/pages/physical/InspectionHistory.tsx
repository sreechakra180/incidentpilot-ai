import { Fragment, useState } from "react";
import { Empty, ErrorNote, Loading, PageHeader, Panel, StatusText } from "../../components/ui";
import { usePoll } from "../../hooks/usePoll";
import { get } from "../../services/api";
import type { Mission } from "../../types";
import { fmtDateTime } from "../../utils/format";
import MissionEvidence from "./MissionEvidence";

export default function InspectionHistory() {
  const { data, error, loading } = usePoll(() => get<Mission[]>("/cyberwave/inspection", { limit: 200 }), 10000);
  const [open, setOpen] = useState<number | null>(null);
  return (
    <>
      <PageHeader title="Inspection history" intro="Every mission ever planned, including blocked and rejected ones, with who approved it and what the twin reported." />
      <ErrorNote error={error} />
      {loading && !data ? <Loading /> : data?.length ? (
        <Panel className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="border-b border-rule text-xs text-mute">
              <tr>{["Mission", "Target", "Incident", "Mode", "Status", "Approved by", "Planned", ""].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {data.map((m) => (
                <Fragment key={m.id}>
                  <tr>
                    <td className="px-3 py-2">#{m.id}</td><td>{m.asset}</td><td>{m.incident_id ?? "—"}</td><td>{m.mode}</td>
                    <td><StatusText status={m.status} /></td><td>{m.approved_by ?? "—"}</td><td>{fmtDateTime(m.created_at)}</td>
                    <td className="pr-3 text-right"><button className="text-xs text-info hover:underline" aria-expanded={open === m.id}
                      onClick={() => setOpen(open === m.id ? null : m.id)}>{open === m.id ? "Hide evidence" : "Show evidence"}</button></td>
                  </tr>
                  {open === m.id && <tr><td colSpan={8} className="bg-navy-850 p-3">{m.error && <p className="mb-2 text-xs text-[#F8B4B2]">{m.error}</p>}<MissionEvidence missionId={m.id} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </Panel>
      ) : <Empty title="No missions yet" />}
    </>
  );
}
