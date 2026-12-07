import { Activity, FileSearch, ShieldCheck, UserCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

const HIGHLIGHTS = [
  { icon: Activity, title: "Intelligent anomaly detection", desc: "Isolation Forest catches multi-metric drift before outages escalate." },
  { icon: FileSearch, title: "Evidence-grounded AI investigation", desc: "LangGraph & Olostep separate confirmed telemetry from hypotheses." },
  { icon: UserCheck, title: "Human-approved remediation", desc: "Allowlisted actions require explicit human sign-off with full audit trails." },
];

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-navy-950 text-ink lg:grid lg:grid-cols-[1.05fr_1fr]">
      {/* Left Brand & Infrastructure Illustration Panel */}
      <aside className="hidden flex-col justify-between border-r border-rule bg-navy-850 p-10 lg:flex">
        <div>
          <Link to="/welcome" className="inline-flex items-center gap-2.5">
            <span className="flex size-9 items-center justify-center rounded-lg border border-cyan/30 bg-cyan/10 text-cyan">
              <ShieldCheck size={20} aria-hidden />
            </span>
            <span className="text-lg font-semibold tracking-tight text-ink">IncidentPilot AI</span>
          </Link>

          <div className="mt-12 max-w-md">
            <h1 className="text-3xl font-semibold leading-tight tracking-tight text-ink">
              Build reliable systems. Recover with intelligence.
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-mute">
              Your autonomous AI SRE companion for detecting, investigating and recovering from production incidents.
            </p>
          </div>

          <div className="mt-10 space-y-4">
            {HIGHLIGHTS.map((h, i) => {
              const Icon = h.icon;
              return (
                <div
                  key={h.title}
                  className="fade-up flex items-start gap-3 rounded-xl border border-rule bg-navy-800/70 p-3.5"
                  style={{ animationDelay: `${i * 90}ms` }}
                >
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg border border-cyan/25 bg-cyan/10 text-cyan">
                    <Icon size={16} aria-hidden />
                  </span>
                  <div>
                    <p className="text-sm font-medium text-ink">{h.title}</p>
                    <p className="mt-0.5 text-xs text-mute">{h.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Subtle animated infrastructure network SVG */}
        <div className="mt-8 rounded-xl border border-rule bg-navy-950/70 p-4">
          <p className="mb-2 text-[11px] font-semibold tracking-wider text-faint">TELEMETRY &amp; AGENT MESH</p>
          <svg viewBox="0 0 380 70" className="h-16 w-full" aria-hidden>
            <line x1="36" y1="35" x2="140" y2="35" stroke="#24364D" strokeWidth="2" />
            <line x1="140" y1="35" x2="244" y2="35" stroke="#24364D" strokeWidth="2" />
            <line x1="244" y1="35" x2="344" y2="35" stroke="#24364D" strokeWidth="2" />
            <line x1="36" y1="35" x2="140" y2="35" stroke="#35D6E8" strokeWidth="2" className="dash-flow" />
            <line x1="140" y1="35" x2="244" y2="35" stroke="#438BFF" strokeWidth="2" className="dash-flow" />
            <line x1="244" y1="35" x2="344" y2="35" stroke="#39C98A" strokeWidth="2" className="dash-flow" />
            {[
              { x: 36, label: "App", color: "#35D6E8" },
              { x: 140, label: "ML", color: "#FFB84D" },
              { x: 244, label: "RCA", color: "#438BFF" },
              { x: 344, label: "Safe Fix", color: "#39C98A" },
            ].map((n) => (
              <g key={n.label}>
                <circle cx={n.x} cy="35" r="11" fill="#111D30" stroke={n.color} strokeWidth="2" />
                <text x={n.x} y="60" textAnchor="middle" fill="#98A9BD" fontSize="10">{n.label}</text>
              </g>
            ))}
          </svg>
        </div>
      </aside>

      {/* Right Authentication Card Panel */}
      <main className="flex flex-col items-center justify-center px-5 py-10 sm:px-8">
        <div className="mb-6 flex items-center gap-2 lg:hidden">
          <ShieldCheck size={22} className="text-cyan" aria-hidden />
          <span className="text-base font-semibold text-ink">IncidentPilot AI</span>
        </div>
        <div className="w-full max-w-md">{children}</div>
      </main>
    </div>
  );
}
