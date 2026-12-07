import { Pause, Play } from "lucide-react";
import { useEffect, useState } from "react";

const STAGES = [
  { key: "telemetry", label: "TELEMETRY COLLECTION", detail: "Streaming host, OTel, and log signals" },
  { key: "anomaly", label: "ANOMALY DETECTED", detail: "Isolation Forest flags multi-metric drift" },
  { key: "investigate", label: "AI INVESTIGATION", detail: "LangGraph agents gather logs & deploys" },
  { key: "rca", label: "ROOT CAUSE IDENTIFIED", detail: "Evidence correlated with Olostep docs" },
  { key: "propose", label: "REMEDIATION PROPOSED", detail: "Allowlisted action ranked by risk" },
  { key: "approve", label: "HUMAN APPROVAL", detail: "On-call engineer reviews & approves" },
  { key: "verify", label: "RECOVERY VERIFIED", detail: "Before/after metrics confirm stability" },
] as const;

export default function IncidentWorkflowAnimation() {
  const [active, setActive] = useState(0);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (mq.matches || paused) return;
    const id = setInterval(() => setActive((i) => (i + 1) % STAGES.length), 850);
    return () => clearInterval(id);
  }, [paused]);

  const progressPct = Math.round(((active + 1) / STAGES.length) * 100);

  return (
    <section className="w-full px-6 pb-14 lg:px-12">
      <div className="rounded-xl border border-rule bg-navy-850/90 p-5 sm:p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold tracking-wider text-cyan">AUTONOMOUS LIFECYCLE</p>
            <h2 className="mt-1 text-lg font-semibold text-ink">End-to-end incident response pipeline</h2>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-mute">
              Stage {active + 1} of {STAGES.length} ({progressPct}%)
            </span>
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              aria-label={paused ? "Play workflow animation" : "Pause workflow animation"}
              className="inline-flex items-center gap-1.5 rounded-md border border-rule bg-navy-800 px-2.5 py-1 text-xs text-mute hover:text-ink"
            >
              {paused ? <Play size={12} /> : <Pause size={12} />}
              {paused ? "Play" : "Pause"}
            </button>
          </div>
        </div>

        <div className="mb-5 h-1.5 w-full overflow-hidden rounded-full bg-navy-700">
          <div
            className="h-full rounded-full bg-cyan transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-7">
          {STAGES.map((stage, idx) => {
            const isCurrent = idx === active;
            const isDone = idx < active;
            return (
              <button
                key={stage.key}
                type="button"
                onClick={() => setActive(idx)}
                className={`relative rounded-lg border p-3 text-left transition-all ${
                  isCurrent
                    ? "border-cyan bg-cyan/10 shadow-md"
                    : isDone
                    ? "border-ok/40 bg-ok/5"
                    : "border-rule bg-navy-800/60 hover:border-faint"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[10px] font-semibold text-faint">0{idx + 1}</span>
                  <span
                    className={`size-2 rounded-full ${
                      isCurrent ? "pulse-dot bg-cyan" : isDone ? "bg-ok" : "bg-navy-700"
                    }`}
                  />
                </div>
                <p className={`mt-2 text-[11px] font-semibold leading-snug ${isCurrent ? "text-cyan" : "text-ink"}`}>
                  {stage.label}
                </p>
                <p className="mt-1 text-[11px] leading-snug text-mute">{stage.detail}</p>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
