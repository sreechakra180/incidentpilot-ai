const STAGES = [
  ["open", "Detected"], ["investigating", "Investigating"], ["awaiting_approval", "Awaiting approval"],
  ["remediating", "Remediating"], ["verifying", "Verifying"], ["resolved", "Resolved"],
] as const;
const ORDER: Record<string, number> = {
  open: 0, investigating: 1, investigated: 2, awaiting_approval: 2, remediating: 3, verifying: 4,
  remediation_failed: 3, resolved: 5, closed: 5,
};

/** Flight-progress style track for an incident's lifecycle. */
export default function StageTrack({ status, compact }: { status: string; compact?: boolean }) {
  const at = ORDER[status] ?? 0;
  const failed = status === "remediation_failed";
  return (
    <ol className="flex items-center gap-1" aria-label={`Incident stage: ${status.replace(/_/g, " ")}`}>
      {STAGES.map(([key, label], i) => {
        const done = i < at || (i === at && key === "resolved");
        const current = i === at && key !== "resolved";
        const cls = done ? "bg-ok/70" : current ? (failed ? "bg-bad" : key === "awaiting_approval" ? "bg-pager" : "bg-info") : "bg-navy-700";
        return (
          <li key={key} className="flex items-center gap-1" aria-current={current ? "step" : undefined}>
            <span title={label} className={`block h-1.5 rounded-full ${compact ? "w-5" : "w-10"} ${cls}`} />
            {!compact && current && <span className={`text-xs ${failed ? "text-bad" : key === "awaiting_approval" ? "text-pager" : "text-info"}`}>{failed ? "Remediation failed" : label}</span>}
          </li>
        );
      })}
    </ol>
  );
}
