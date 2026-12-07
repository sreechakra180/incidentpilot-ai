import { CheckCircle2, FileSearch, ShieldAlert, Wrench } from "lucide-react";

export default function ProductPreview() {
  return (
    <section id="preview" className="w-full px-6 py-16 lg:px-12">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold tracking-wider text-cyan">PRODUCT COMMAND CENTER</p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
            One intelligent command center for your infrastructure.
          </h2>
        </div>
        <span className="rounded border border-rule bg-navy-800 px-2.5 py-1 text-[11px] font-medium text-mute">
          Illustrative Preview — Connect your app for live data
        </span>
      </div>

      {/* Browser-window frame */}
      <div className="overflow-hidden rounded-xl border border-rule bg-navy-850 shadow-2xl">
        <div className="flex items-center justify-between border-b border-rule bg-navy-800 px-4 py-2.5">
          <div className="flex items-center gap-2">
            <span className="size-2.5 rounded-full bg-bad/80" />
            <span className="size-2.5 rounded-full bg-pager/80" />
            <span className="size-2.5 rounded-full bg-ok/80" />
          </div>
          <div className="rounded bg-navy-950 px-3 py-1 font-mono text-[11px] text-mute">
            app.incidentpilot.ai/investigation/INC-0142
          </div>
          <span className="text-[11px] text-ok">TLS · Isolated</span>
        </div>

        <div className="grid gap-4 p-5 lg:grid-cols-3">
          {/* Column 1: Infra & App Health + Incident Timeline */}
          <div className="space-y-4">
            <div className="rounded-lg border border-rule bg-navy-800 p-3.5">
              <p className="text-xs font-semibold text-ink">Infrastructure &amp; App Health</p>
              <div className="mt-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-mute">checkout-api (prod)</span>
                  <span className="text-bad">Degraded · 940 ms</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-mute">postgres-primary</span>
                  <span className="text-pager">98 / 100 conns</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-mute">auth-service</span>
                  <span className="text-ok">Healthy · 24 ms</span>
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-rule bg-navy-800 p-3.5">
              <p className="text-xs font-semibold text-ink">Incident Timeline</p>
              <ul className="mt-3 space-y-2 text-xs text-mute">
                <li className="flex items-center gap-2"><span className="size-1.5 rounded-full bg-bad" /> 02:14 UTC — Anomaly score 0.91</li>
                <li className="flex items-center gap-2"><span className="size-1.5 rounded-full bg-cyan" /> 02:14 UTC — LangGraph RCA started</li>
                <li className="flex items-center gap-2"><span className="size-1.5 rounded-full bg-ok" /> 02:15 UTC — Olostep cited PG docs</li>
              </ul>
            </div>
          </div>

          {/* Column 2: AI Investigation & Root-Cause Evidence */}
          <div className="rounded-lg border border-rule bg-navy-800 p-4">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                <FileSearch size={14} className="text-cyan" /> AI Root-Cause Evidence
              </span>
              <span className="rounded bg-cyan/15 px-2 py-0.5 text-[11px] font-medium text-cyan">0.89 confidence</span>
            </div>
            <p className="mt-3 text-sm font-medium text-ink">PostgreSQL connection pool exhaustion</p>
            <div className="mt-3 space-y-2 text-xs">
              <div className="rounded border border-rule bg-navy-950 p-2.5">
                <p className="font-semibold text-ok">Confirmed Evidence</p>
                <p className="mt-1 text-mute">FATAL: remaining connection slots are reserved; latency spiked 6 min after v2.4.1 deploy.</p>
              </div>
              <div className="rounded border border-rule bg-navy-950 p-2.5">
                <p className="font-semibold text-cyan">Olostep External Reference</p>
                <p className="mt-1 text-mute">postgresql.org/docs — max_connections &amp; pool_size tuning guidance.</p>
              </div>
            </div>
          </div>

          {/* Column 3: Remediation Approval */}
          <div className="flex flex-col justify-between rounded-lg border border-rule bg-navy-800 p-4">
            <div>
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                  <Wrench size={14} className="text-pager" /> Remediation Approval
                </span>
                <span className="rounded bg-pager/15 px-2 py-0.5 text-[11px] font-medium text-pager">Awaiting human</span>
              </div>
              <p className="mt-3 text-sm font-medium text-ink">Roll back checkout-api to v2.4.0</p>
              <p className="mt-1 text-xs text-mute">
                Allowlisted action only. Risk: Medium. Verifies latency &amp; DB slots automatically after execution.
              </p>
            </div>
            <div className="mt-4 flex items-center justify-between gap-2 border-t border-rule pt-3 text-xs">
              <span className="inline-flex items-center gap-1 text-ok">
                <CheckCircle2 size={13} /> Human-gated
              </span>
              <span className="inline-flex items-center gap-1 rounded bg-cyan/20 px-2.5 py-1 font-medium text-cyan">
                <ShieldAlert size={12} /> Approve Action
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
