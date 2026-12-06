import { useState } from "react";
import IncidentStrip from "../components/IncidentStrip";
import { Empty, ErrorNote, Loading, PageHeader } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Incident } from "../types";

const FILTERS: [string, string][] = [
  ["", "All"], ["open,investigating,investigated,awaiting_approval,remediating,verifying,remediation_failed", "Open"],
  ["awaiting_approval", "Waiting for approval"], ["resolved", "Resolved"],
];

export default function Incidents() {
  const [status, setStatus] = useState(FILTERS[1][0]);
  const [physical, setPhysical] = useState(false);
  const { data, error, loading } = usePoll(
    () => get<Incident[]>("/incidents", { status: status || undefined, category: physical ? "physical" : undefined }), 5000, [status, physical]);
  return (
    <>
      <PageHeader title="Incident management"
        intro="Incidents open automatically when the anomaly model flags a service repeatedly. Open one to see the AI investigation." />
      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Filter incidents">
        {FILTERS.map(([v, label]) => (
          <button key={label} onClick={() => setStatus(v)} aria-pressed={status === v}
            className={`rounded-full border px-3 py-1 text-sm ${status === v ? "border-pager text-pager" : "border-rule text-mute hover:text-ink"}`}>
            {label}
          </button>
        ))}
        <label className="ml-2 flex items-center gap-2 text-sm text-mute">
          <input type="checkbox" checked={physical} onChange={(e) => setPhysical(e.target.checked)} className="accent-[#F2B544]" />
          Physical only
        </label>
      </div>
      <ErrorNote error={error} />
      {loading && !data ? <Loading /> : data?.length ? (
        <div className="flex flex-col gap-2">{data.map((i) => <IncidentStrip key={i.id} inc={i} />)}</div>
      ) : <Empty title="No incidents match this filter" />}
    </>
  );
}
