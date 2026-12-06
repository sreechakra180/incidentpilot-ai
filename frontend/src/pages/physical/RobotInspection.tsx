import { Check, Play, X } from "lucide-react";
import { useState } from "react";
import { Button, Empty, ErrorNote, inputCls, KV, PageHeader, Panel, Section, SourceTag, StatusText } from "../../components/ui";
import { useToast } from "../../context/ToastContext";
import { usePoll } from "../../hooks/usePoll";
import { errorMessage, get, operatorName, post } from "../../services/api";
import type { Incident, Mission } from "../../types";
import { ago, humanize, num } from "../../utils/format";
import MissionEvidence from "./MissionEvidence";
import type { Asset } from "./PhysicalInfrastructure";

export default function RobotInspection() {
  const toast = useToast();
  const assets = usePoll(() => get<Asset[]>("/physical/assets"), 0);
  const incidents = usePoll(() => get<Incident[]>("/incidents", { category: "physical", limit: 20 }), 10000);
  const missions = usePoll(() => get<Mission[]>("/cyberwave/inspection", { limit: 20 }), 4000);
  const [assetKey, setAssetKey] = useState("rack-04");
  const [incidentId, setIncidentId] = useState("");
  const [distance, setDistance] = useState(1);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const list = missions.data ?? [];
  const current = list.find((m) => m.id === selected) ?? list[0];

  const plan = async () => {
    setBusy(true);
    try {
      const m = await post<Mission>("/cyberwave/inspection/plan", {
        asset_key: assetKey, incident_id: incidentId ? +incidentId : null, distance_m: distance, requested_by: operatorName.get() });
      toast(m.status === "awaiting_approval" ? `Mission #${m.id} planned. Review and approve it to dispatch.` : `Mission #${m.id} is blocked: ${m.error}`, m.status === "blocked" ? "bad" : "ok");
      setSelected(m.id); missions.refresh();
    } catch (e) { toast(errorMessage(e), "bad"); } finally { setBusy(false); }
  };
  const decide = async (m: Mission, decision: "approved" | "rejected") => {
    try {
      await post("/cyberwave/inspection/approve", { mission_id: m.id, approver: operatorName.get(), decision, comment });
      toast(decision === "approved" ? `Mission #${m.id} approved and dispatched in ${m.mode} mode` : `Mission #${m.id} rejected`, "ok");
      setComment(""); missions.refresh();
    } catch (e) { toast(errorMessage(e), "bad"); }
  };
  const cancel = async (m: Mission) => {
    try { const r = await post<{ note: string }>(`/cyberwave/inspection/${m.id}/cancel`); toast(r.note, "info"); missions.refresh(); }
    catch (e) { toast(errorMessage(e), "bad"); }
  };
  const plan_ = (current?.plan ?? {}) as { summary?: string; warnings?: string[]; missing_requirements?: string[]; instructions?: string[];
    readiness?: { ready: boolean; checks: { check: string; passed: boolean; detail?: string }[] } };

  return (
    <>
      <PageHeader title="Robot inspection"
        intro="Plan a short walk for the Go2 twin to the affected rack. Cyberwave drafts the plan; nothing moves until you approve it." />
      <ErrorNote error={missions.error} />
      <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
        <div className="flex flex-col gap-6">
          <Section title="Plan a mission">
            <Panel className="flex flex-col gap-3 p-4">
              <label className="text-sm">Inspection target
                <select className={`${inputCls} mt-1`} value={assetKey} onChange={(e) => setAssetKey(e.target.value)}>
                  {(assets.data ?? []).filter((a) => a.kind !== "robot").map((a) => <option key={a.asset_key} value={a.asset_key}>{a.name}</option>)}
                </select></label>
              <label className="text-sm">Linked incident
                <select className={`${inputCls} mt-1`} value={incidentId} onChange={(e) => setIncidentId(e.target.value)}>
                  <option value="">None</option>
                  {(incidents.data ?? []).map((i) => <option key={i.id} value={i.id}>{i.key}: {i.title.slice(0, 50)}</option>)}
                </select></label>
              <label className="text-sm">Walk distance: {distance.toFixed(1)} m
                <input type="range" min={0.2} max={2} step={0.1} value={distance} onChange={(e) => setDistance(+e.target.value)} className="mt-1 w-full accent-[#F2B544]" /></label>
              <p className="text-xs text-faint">The instruction comes from a fixed template: walk forward this far toward the target, then stop. Free-text robot commands are not accepted.</p>
              <Button kind="primary" onClick={plan} disabled={busy}><Play size={14} />{busy ? "Planning" : "Plan mission"}</Button>
            </Panel>
          </Section>
          <Section title="Recent missions">
            {list.length ? (
              <Panel className="divide-y divide-rule">
                {list.map((m) => (
                  <button key={m.id} onClick={() => setSelected(m.id)} aria-pressed={current?.id === m.id}
                    className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-navy-700 ${current?.id === m.id ? "bg-navy-700" : ""}`}>
                    <span>#{m.id} {m.asset}</span><span className="flex items-center gap-2 text-xs text-mute">{ago(m.created_at)}<StatusText status={m.status} /></span>
                  </button>
                ))}
              </Panel>
            ) : <p className="text-sm text-mute">No missions yet.</p>}
          </Section>
        </div>

        {current ? (
          <div className="flex min-w-0 flex-col gap-6">
            <Section title={`Mission #${current.id}`} aside={<><SourceTag source="cyberwave" label={`${current.mode} mode`} /><StatusText status={current.status} /></>}>
              <Panel className={`p-4 ${current.status === "awaiting_approval" ? "border-pager/60" : ""}`}>
                <p className="text-sm">{current.instruction}</p>
                {plan_.summary && <p className="mt-2 text-sm text-mute">Cyberwave plan: {plan_.summary}</p>}
                {plan_.warnings?.length ? <p className="mt-1 text-xs text-warn">Warnings: {plan_.warnings.join("; ")}</p> : null}
                {current.error && <p className="mt-2 text-sm text-[#F8B4B2]">{current.error}</p>}
                {plan_.instructions && <ol className="mt-2 flex list-decimal flex-col gap-1 pl-5 text-xs text-mute">{plan_.instructions.map((x, i) => <li key={i}>{x}</li>)}</ol>}
                {plan_.readiness && (
                  <ul className="mt-3 flex flex-col gap-1 text-xs">
                    {plan_.readiness.checks.map((c, i) => <li key={i} className={c.passed ? "text-ok" : "text-[#F8B4B2]"}>{c.passed ? "Passed" : "Failed"}: {c.check}{c.detail ? `, ${c.detail}` : ""}</li>)}
                  </ul>
                )}
                {current.status === "awaiting_approval" && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    <input className={`${inputCls} min-w-0 flex-1`} placeholder="Comment for the audit log (optional)" aria-label="Comment" value={comment} onChange={(e) => setComment(e.target.value)} />
                    <Button kind="primary" onClick={() => decide(current, "approved")}><Check size={14} />Approve and dispatch</Button>
                    <Button kind="danger" onClick={() => decide(current, "rejected")}><X size={14} />Reject</Button>
                  </div>
                )}
                {["running", "dispatching", "approved"].includes(current.status) && <div className="mt-3"><Button kind="danger" onClick={() => cancel(current)}>Stop tracking mission</Button></div>}
              </Panel>
            </Section>
            {current.inspection && (
              <Section title="Outcome">
                <Panel className="p-4">
                  <KV rows={[
                    ["Movement", current.inspection.motion_verified ? <span className="text-ok">Verified from twin position</span> : <span className="text-warn">Not verified</span>],
                    ["Displacement", current.inspection.displacement_m == null ? "Unknown" : `${num(current.inspection.displacement_m, 3)} m`],
                    ["Camera", current.inspection.camera_available ? "Frame captured" : "Unavailable"],
                  ]} />
                  <p className="mt-2 text-xs text-mute">{current.inspection.summary}</p>
                </Panel>
              </Section>
            )}
            <Section title="Evidence"><MissionEvidence missionId={current.id} /></Section>
            <Section title="Mission log">
              <Panel className="p-3">
                <ol className="flex flex-col gap-1 text-xs text-mute">{current.history.map((h, i) => <li key={i}><span className="text-ink">{humanize(h.event)}</span> {ago(h.at)}</li>)}</ol>
              </Panel>
            </Section>
          </div>
        ) : <Empty title="No mission selected">Plan a mission to inspect a rack.</Empty>}
      </div>
    </>
  );
}
