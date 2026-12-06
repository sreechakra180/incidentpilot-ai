import { Activity, Bot, Cpu, Globe, Server, Sparkles, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { humanize } from "../utils/format";

/* ---------- provenance ---------- */
export type Source = "real" | "simulated" | "ml" | "olostep" | "cyberwave" | "prometheus" | "logs" | "llm";
const SOURCES: Record<Source, { label: string; icon: LucideIcon; cls: string }> = {
  real: { label: "Real host", icon: Server, cls: "text-ok border-ok/40" },
  simulated: { label: "Simulated", icon: Activity, cls: "text-mute border-faint/60 hatch" },
  ml: { label: "ML model", icon: Cpu, cls: "text-info border-info/40" },
  olostep: { label: "Olostep", icon: Globe, cls: "text-[#B79CF5] border-[#B79CF5]/40" },
  cyberwave: { label: "Cyberwave", icon: Bot, cls: "text-[#5FD0E8] border-[#5FD0E8]/40" },
  prometheus: { label: "Prometheus", icon: Activity, cls: "text-[#F08A4B] border-[#F08A4B]/40" },
  logs: { label: "App logs", icon: Activity, cls: "text-mute border-faint/60" },
  llm: { label: "LLM-written", icon: Sparkles, cls: "text-pager border-pager/40" },
};
export function SourceTag({ source, label }: { source: Source; label?: string }) {
  const s = SOURCES[source];
  const Icon = s.icon;
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] leading-none ${s.cls}`}>
      <Icon size={11} aria-hidden /> {label ?? s.label}
    </span>
  );
}

/* ---------- status ---------- */
const TONE: Record<string, string> = {
  healthy: "bg-ok", running: "bg-ok", online: "bg-ok", resolved: "bg-ok", completed: "bg-ok", succeeded: "bg-ok",
  approved: "bg-ok", connected: "bg-ok", up: "bg-ok", configured: "bg-ok",
  degraded: "bg-warn", medium: "bg-warn", awaiting_approval: "bg-pager", proposed: "bg-pager", investigating: "bg-info",
  verifying: "bg-info", remediating: "bg-info", dispatching: "bg-info", planned: "bg-info", executing: "bg-info",
  down: "bg-bad", critical: "bg-bad", high: "bg-bad", failed: "bg-bad", rejected: "bg-faint", blocked: "bg-bad",
  remediation_failed: "bg-bad", not_configured: "bg-faint", cancelled: "bg-faint", low: "bg-faint",
};
export const toneOf = (s: string) => TONE[s] ?? "bg-faint";

export function Dot({ status, pulse }: { status: string; pulse?: boolean }) {
  return <span aria-hidden className={`inline-block size-2 shrink-0 rounded-full ${toneOf(status)} ${pulse ? "pulse-dot" : ""}`} />;
}
export function StatusText({ status }: { status: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <Dot status={status} /> {humanize(status)}
    </span>
  );
}
const SEV: Record<string, string> = {
  critical: "border-bad text-bad", high: "border-bad/70 text-[#F48A86]", medium: "border-warn/70 text-warn", low: "border-faint text-mute",
};
export function SeverityBadge({ severity }: { severity: string }) {
  return <span className={`rounded border px-1.5 py-0.5 text-xs ${SEV[severity] ?? SEV.low}`}>{humanize(severity)}</span>;
}
export const severityBorder = (s: string) =>
  ({ critical: "border-l-bad", high: "border-l-[#F48A86]", medium: "border-l-warn", low: "border-l-faint" })[s] ?? "border-l-faint";

/* ---------- layout pieces ---------- */
export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
      <div className="max-w-3xl">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {intro && <p className="mt-1 text-sm text-mute">{intro}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, aside, children, className = "" }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 ${className}`}>
      <div className="mb-2 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {aside && <div className="flex items-center gap-2">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

export function Panel({ children, className = "", simulated }: { children: ReactNode; className?: string; simulated?: boolean }) {
  return <div className={`rounded-md border border-rule bg-navy-800 ${simulated ? "hatch" : ""} ${className}`}>{children}</div>;
}

export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "bad" | "pager" | "ok" }) {
  const t = tone === "bad" ? "text-bad" : tone === "pager" ? "text-pager" : tone === "ok" ? "text-ok" : "text-ink";
  return (
    <div className="min-w-0 px-4 py-3">
      <div className="text-xs text-mute">{label}</div>
      <div className={`mt-0.5 text-2xl font-semibold ${t}`}>{value}</div>
      {note && <div className="mt-0.5 text-xs text-faint">{note}</div>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-rule px-5 py-8 text-center">
      <p className="text-sm font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-lg text-sm text-mute">{children}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div role="alert" className="mb-4 rounded-md border border-bad/50 bg-bad/10 px-4 py-2.5 text-sm text-[#F8B4B2]">{error}</div>;
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="py-8 text-center text-sm text-mute">{label}…</div>;
}

type BtnKind = "primary" | "secondary" | "danger" | "ghost";
const BTN: Record<BtnKind, string> = {
  primary: "bg-pager text-navy-950 hover:bg-[#F6C66A] font-semibold",
  secondary: "border border-rule bg-navy-700 hover:border-mute text-ink",
  danger: "border border-bad/60 text-[#F8B4B2] hover:bg-bad/15",
  ghost: "text-mute hover:text-ink",
};
export function Button({ kind = "secondary", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind }) {
  return (
    <button
      {...p}
      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${BTN[kind]} ${className}`}
    />
  );
}

export function KV({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(7rem,auto)_1fr] gap-x-4 gap-y-1.5 text-sm">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-mute">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export const inputCls =
  "w-full rounded-md border border-rule bg-navy-950 px-3 py-1.5 text-sm text-ink placeholder:text-faint focus:border-pager focus:outline-none";
