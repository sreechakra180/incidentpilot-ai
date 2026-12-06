import {
  Bot, Boxes, ClipboardCheck, Cpu, FileSearch, Gauge, Globe, History, LayoutDashboard, Menu, Settings,
  ShieldCheck, Siren, Thermometer, Wrench, X, type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { Dot } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import { ago } from "../utils/format";

type Item = [string, string, LucideIcon];
const GROUPS: [string, Item[]][] = [
  ["Operations", [
    ["/", "Overview", LayoutDashboard], ["/infrastructure", "Infrastructure", Gauge], ["/incidents", "Incidents", Siren],
    ["/investigation", "AI investigation", FileSearch], ["/olostep", "Olostep intelligence", Globe],
    ["/remediation", "Remediation", Wrench], ["/verification", "Recovery verification", ClipboardCheck],
  ]],
  ["Physical operations", [
    ["/physical/cyberwave", "Cyberwave overview", Bot], ["/physical/infrastructure", "Physical infrastructure", Thermometer],
    ["/physical/inspection", "Robot inspection", Boxes], ["/physical/investigation", "Physical investigation", Cpu],
    ["/physical/history", "Inspection history", History],
  ]],
  ["System", [["/settings", "Settings", Settings]]],
];

interface Health {
  status: string; dependencies: Record<string, string>;
  monitoring: { running: boolean; ticks: number; last_tick: string | null };
}

function StatusStrip() {
  const { data, error } = usePoll(() => get<Health>("/health"), 5000);
  const deps = data?.dependencies ?? {};
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-rule bg-navy-950 px-5 py-2 text-xs text-mute">
      {error ? (
        <span className="flex items-center gap-1.5 text-bad"><Dot status="down" /> Backend unreachable</span>
      ) : (
        <span className="flex items-center gap-1.5">
          <Dot status={data?.monitoring.running ? "running" : "degraded"} pulse={data?.monitoring.running} />
          {data?.monitoring.running ? `Monitoring live, last tick ${ago(data.monitoring.last_tick)}` : "Monitoring loop stopped"}
        </span>
      )}
      {Object.entries(deps).map(([k, v]) => (
        <span key={k} className="flex items-center gap-1.5" title={`${k}: ${v}`}>
          <Dot status={v === "memory_fallback" ? "degraded" : v} /> {k === "llm" ? "LLM" : k[0].toUpperCase() + k.slice(1)}
          {v !== "up" && v !== "configured" && <span className="text-faint">({v.replace(/_/g, " ")})</span>}
        </span>
      ))}
    </div>
  );
}

export default function AppLayout() {
  const [open, setOpen] = useState(false);
  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-5 px-3 py-4">
      {GROUPS.map(([group, items]) => (
        <div key={group}>
          <p className="px-2 pb-1.5 text-xs font-medium text-faint">{group}</p>
          <ul className="flex flex-col gap-0.5">
            {items.map(([to, label, Icon]) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={to === "/"}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm ${
                      isActive ? "bg-navy-700 text-ink shadow-[inset_3px_0_0_var(--color-pager)]" : "text-mute hover:bg-navy-800 hover:text-ink"}`}
                >
                  <Icon size={16} aria-hidden /> {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15rem_1fr]">
      <aside className="hidden border-r border-rule bg-navy-950 lg:block">
        <div className="sticky top-0 max-h-screen overflow-y-auto">
          <Brand />
          {nav}
        </div>
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 bg-navy-950/95 lg:hidden">
          <div className="flex items-center justify-between pr-3"><Brand /><button aria-label="Close menu" onClick={() => setOpen(false)} className="p-2"><X /></button></div>
          {nav}
        </div>
      )}
      <div className="min-w-0">
        <div className="flex items-center gap-2 border-b border-rule bg-navy-950 px-3 py-2 lg:hidden">
          <button aria-label="Open menu" onClick={() => setOpen(true)} className="p-1.5"><Menu /></button>
          <span className="font-semibold">IncidentPilot AI</span>
        </div>
        <StatusStrip />
        <main className="mx-auto max-w-[1400px] px-5 py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-5 pb-2 pt-5">
      <ShieldCheck className="text-pager" size={22} aria-hidden />
      <div>
        <p className="text-[15px] font-semibold leading-tight">IncidentPilot AI</p>
        <p className="text-xs text-faint">On-call SRE copilot</p>
      </div>
    </div>
  );
}
