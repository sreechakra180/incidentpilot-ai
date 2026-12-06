import { Check, ShieldAlert, X } from "lucide-react";
import { useState } from "react";
import { useToast } from "../context/ToastContext";
import { errorMessage, operatorName, post } from "../services/api";
import type { Action } from "../types";
import { fmtDateTime, humanize } from "../utils/format";
import { Button, inputCls, StatusText } from "./ui";

const RISK: Record<string, string> = { low: "text-mute border-faint", medium: "text-warn border-warn/60", high: "text-bad border-bad/60" };

/** A proposed allow-listed action. Approving runs it against the simulated environment, then verifies recovery. */
export default function ActionCard({ action, onChange }: { action: Action; onChange?: () => void }) {
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (decision: "approved" | "rejected") => {
    setBusy(true);
    try {
      await post(`/incidents/${action.incident_id}/approve`, { action_id: action.id, approver: operatorName.get(), decision, comment });
      toast(decision === "approved" ? `Approved: ${action.title}. Executing, then verifying recovery.` : `Rejected: ${action.title}`, decision === "approved" ? "ok" : "info");
      onChange?.();
    } catch (e) {
      toast(errorMessage(e), "bad");
    } finally {
      setBusy(false);
    }
  };
  const pending = action.status === "proposed";
  return (
    <article className={`rounded-md border bg-navy-800 p-4 ${pending ? "border-pager/50" : "border-rule"}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{action.title}</h3>
          <p className="text-xs text-mute">
            {humanize(action.action_type)} on {action.target_service}{action.incident_key ? `, ${action.incident_key}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className={`rounded border px-1.5 py-0.5 text-xs ${RISK[action.risk_level]}`}>{humanize(action.risk_level)} risk</span>
          <StatusText status={action.status} />
        </div>
      </div>
      <p className="mt-2 text-sm">{action.reason}</p>
      <p className="mt-1 flex gap-1.5 text-xs text-mute"><ShieldAlert size={13} className="mt-0.5 shrink-0" aria-hidden />{action.potential_impact}</p>
      {Object.keys(action.parameters ?? {}).length > 0 && (
        <p className="mt-1 text-xs text-faint">Parameters: {Object.entries(action.parameters).map(([k, v]) => `${k} = ${String(v)}`).join(", ")}</p>
      )}
      {pending ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <label className="sr-only" htmlFor={`c-${action.id}`}>Comment</label>
          <input id={`c-${action.id}`} className={`${inputCls} min-w-0 flex-1`} placeholder="Comment for the audit log (optional)"
            value={comment} onChange={(e) => setComment(e.target.value)} />
          <Button kind="primary" disabled={busy} onClick={() => decide("approved")}><Check size={15} />Approve and run</Button>
          <Button kind="danger" disabled={busy} onClick={() => decide("rejected")}><X size={15} />Reject</Button>
        </div>
      ) : (
        <div className="mt-2 text-xs text-mute">
          {action.approvals.map((a, i) => <p key={i}>{humanize(a.decision)} by {a.approver} at {fmtDateTime(a.created_at)}{a.comment ? `: "${a.comment}"` : ""}</p>)}
          {action.result && <pre className="mt-1 overflow-x-auto whitespace-pre-wrap rounded bg-navy-950 p-2 text-[11px] text-faint">{JSON.stringify(action.result, null, 1)}</pre>}
        </div>
      )}
    </article>
  );
}
