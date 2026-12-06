import { Link } from "react-router-dom";
import type { Incident } from "../types";
import { ago } from "../utils/format";
import StageTrack from "./StageTrack";
import { SeverityBadge, severityBorder, SourceTag } from "./ui";

/** One incident rendered as a flight-progress strip. */
export default function IncidentStrip({ inc, to }: { inc: Incident; to?: string }) {
  return (
    <Link
      to={to ?? `/investigation/${inc.id}`}
      className={`strip group grid grid-cols-[5.5rem_1fr] gap-x-4 gap-y-1 rounded-md border border-rule bg-navy-800 px-4 py-3 hover:bg-navy-700 sm:grid-cols-[5.5rem_1fr_auto] ${severityBorder(inc.severity)}`}
    >
      <div className="row-span-2 flex flex-col gap-1">
        <span className="text-sm font-semibold">{inc.key}</span>
        <SeverityBadge severity={inc.severity} />
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-medium group-hover:text-white">{inc.title}</p>
        <p className="flex gap-3 text-xs text-mute"><span>{inc.service}</span><span>Detected {ago(inc.detected_at)}</span></p>
      </div>
      <div className="col-start-2 flex flex-wrap items-center gap-3 sm:col-start-3 sm:row-span-2 sm:row-start-1 sm:justify-end">
        <StageTrack status={inc.status} />
        {inc.is_simulated && <SourceTag source="simulated" />}
      </div>
    </Link>
  );
}
