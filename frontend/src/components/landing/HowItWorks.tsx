const STEPS = [
  { num: "01", title: "Telemetry", desc: "Ingest metrics, logs, traces, and deploys from local agents, OTel, Prometheus, or Loki." },
  { num: "02", title: "Anomaly Detection", desc: "Isolation Forest scores multi-metric drift per service without brittle static thresholds." },
  { num: "03", title: "AI Investigation", desc: "LangGraph agents gather logs, deployment context, and affected service graphs." },
  { num: "04", title: "External Research", desc: "Olostep retrieves official technical documentation and cites exact source URLs." },
  { num: "05", title: "Root Cause Analysis", desc: "Confirmed evidence is separated from hypotheses with transparent confidence scores." },
  { num: "06", title: "Human Approval", desc: "On-call engineers review risk levels, impact, and approve allowlisted actions." },
  { num: "07", title: "Recovery Verification", desc: "Automated before/after metric checks confirm the system has stabilized." },
];

export default function HowItWorks() {
  return (
    <section id="how-it-works" className="w-full px-6 py-16 lg:px-12">
      <div className="mb-10 max-w-2xl">
        <p className="text-xs font-semibold tracking-wider text-cyan">HOW IT WORKS</p>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
          From signal to verified recovery in seven auditable steps
        </h2>
      </div>

      {/* Desktop horizontal / Mobile vertical timeline */}
      <div className="relative grid gap-4 md:grid-cols-7 md:gap-3">
        {STEPS.map((s, i) => (
          <div key={s.num} className="relative flex gap-3.5 md:flex-col md:gap-2">
            {i < STEPS.length - 1 && (
              <span
                aria-hidden
                className="absolute left-4 top-8 h-[calc(100%-1rem)] w-px bg-rule md:left-8 md:top-4 md:h-px md:w-[calc(100%-1.5rem)]"
              />
            )}
            <span className="relative z-10 flex size-8 shrink-0 items-center justify-center rounded-full border border-cyan/40 bg-navy-850 text-xs font-semibold text-cyan">
              {s.num}
            </span>
            <div className="pb-4 md:pb-0">
              <h3 className="text-sm font-semibold text-ink">{s.title}</h3>
              <p className="mt-1 text-xs leading-relaxed text-mute">{s.desc}</p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
