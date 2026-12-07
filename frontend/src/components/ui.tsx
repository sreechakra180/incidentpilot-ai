import { Activity, AlertTriangle, Bot, Cpu, Globe, Search, Server, Sparkles, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { humanize } from "../utils/format";

/* ---------- provenance ---------- */
export type Source = "real" | "simulated" | "ml" | "olostep" | "cyberwave" | "prometheus" | "logs" | "llm";
const SOURCES: Record<Source, { label: string; icon: LucideIcon; cls: string }> = {
  real: { label: "Real host", icon: Server, cls: "text-ok border-ok/40 bg-ok/10" },
  simulated: { label: "Simulated", icon: Activity, cls: "text-mute border-faint/50 hatch" },
  ml: { label: "ML model", icon: Cpu, cls: "text-info border-info/40 bg-info/10" },
  olostep: { label: "Olostep", icon: Globe, cls: "text-[#B79CF5] border-[#B79CF5]/40 bg-[#B79CF5]/10" },
  cyberwave: { label: "Cyberwave", icon: Bot, cls: "text-cyan border-cyan/40 bg-cyan/10" },
  prometheus: { label: "Prometheus", icon: Activity, cls: "text-[#F08A4B] border-[#F08A4B]/40 bg-[#F08A4B]/10" },
  logs: { label: "App logs", icon: Activity, cls: "text-mute border-faint/50" },
  llm: { label: "LLM-written", icon: Sparkles, cls: "text-pager border-pager/40 bg-pager/10" },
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
  approved: "bg-ok", connected: "bg-ok", up: "bg-ok", configured: "bg-ok", monitoring: "bg-ok",
  degraded: "bg-warn", medium: "bg-warn", awaiting_approval: "bg-pager", proposed: "bg-pager", investigating: "bg-info",
  verifying: "bg-info", remediating: "bg-info", dispatching: "bg-info", planned: "bg-info", executing: "bg-info",
  pending: "bg-warn", pending_enrollment: "bg-warn",
  down: "bg-bad", critical: "bg-bad", high: "bg-bad", failed: "bg-bad", rejected: "bg-faint", blocked: "bg-bad",
  remediation_failed: "bg-bad", not_configured: "bg-faint", cancelled: "bg-faint", low: "bg-faint", offline: "bg-bad",
};
export const toneOf = (s: string) => TONE[s.toLowerCase()] ?? "bg-faint";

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

export function StatusBadge({ status, pulse }: { status: string; pulse?: boolean }) {
  const s = status.toLowerCase();
  const cls =
    ["healthy", "running", "online", "resolved", "completed", "succeeded", "approved", "connected", "up", "configured", "monitoring"].includes(s)
      ? "border-ok/35 bg-ok/10 text-ok"
      : ["down", "critical", "high", "failed", "blocked", "remediation_failed", "offline", "error"].includes(s)
        ? "border-bad/35 bg-bad/10 text-bad"
        : ["degraded", "medium", "awaiting_approval", "proposed", "pending", "pending_enrollment"].includes(s)
          ? "border-warn/35 bg-warn/10 text-warn"
          : ["investigating", "verifying", "remediating", "dispatching", "planned", "executing"].includes(s)
            ? "border-cyan/35 bg-cyan/10 text-cyan"
            : "border-rule bg-navy-700 text-mute";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      <Dot status={status} pulse={pulse} />
      {humanize(status)}
    </span>
  );
}

export function ConnectionStatus({ status }: { status: string }) {
  return <StatusBadge status={status} pulse={status.toLowerCase() === "connected" || status.toLowerCase() === "monitoring"} />;
}

const SEV: Record<string, string> = {
  critical: "border-bad/50 bg-bad/10 text-bad",
  high: "border-bad/40 bg-bad/5 text-[#F6949B]",
  medium: "border-warn/50 bg-warn/10 text-warn",
  low: "border-rule bg-navy-700 text-mute",
};
export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${SEV[severity.toLowerCase()] ?? SEV.low}`}>
      {humanize(severity)}
    </span>
  );
}
export const severityBorder = (s: string) =>
  ({ critical: "border-l-bad", high: "border-l-[#F6949B]", medium: "border-l-warn", low: "border-l-faint" })[s] ?? "border-l-faint";

/* ---------- layout pieces ---------- */
export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-col gap-4 border-b border-rule pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 max-w-3xl">
        <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">{title}</h1>
        {intro && <p className="mt-1 text-sm text-mute">{intro}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, aside, children, className = "" }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 ${className}`}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold tracking-tight text-ink">{title}</h2>
        {aside && <div className="flex items-center gap-2">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

export function Panel({ children, className = "", simulated }: { children: ReactNode; className?: string; simulated?: boolean }) {
  return (
    <div className={`min-w-0 rounded-lg border border-rule bg-navy-800 ${simulated ? "hatch" : ""} ${className}`}>
      {children}
    </div>
  );
}

export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "bad" | "pager" | "ok" | "cyan" }) {
  const t =
    tone === "bad" ? "text-bad" : tone === "pager" ? "text-pager" : tone === "ok" ? "text-ok" : tone === "cyan" ? "text-cyan" : "text-ink";
  return (
    <div className="min-w-0 px-4 py-3.5">
      <div className="text-xs font-medium text-mute">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tracking-tight ${t}`}>{value}</div>
      {note && <div className="mt-1 text-xs text-faint">{note}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  note,
  icon: Icon,
  tone,
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  icon?: LucideIcon;
  tone?: "bad" | "pager" | "ok" | "cyan";
}) {
  const t =
    tone === "bad" ? "text-bad" : tone === "pager" ? "text-pager" : tone === "ok" ? "text-ok" : tone === "cyan" ? "text-cyan" : "text-ink";
  return (
    <Panel className="p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-mute">{label}</span>
        {Icon && <Icon size={15} className="text-faint" aria-hidden />}
      </div>
      <div className={`mt-2 text-2xl font-semibold tracking-tight ${t}`}>{value}</div>
      {note && <div className="mt-1 text-xs text-faint">{note}</div>}
    </Panel>
  );
}

export function ChartCard({ title, subtitle, children, aside }: { title: string; subtitle?: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <Panel className="p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          {subtitle && <p className="text-xs text-mute">{subtitle}</p>}
        </div>
        {aside}
      </div>
      {children}
    </Panel>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-rule bg-navy-800/40 px-5 py-10 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      {children && <div className="mx-auto mt-1.5 max-w-lg text-sm text-mute">{children}</div>}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-lg border border-dashed border-rule bg-navy-800/50 px-6 py-12 text-center">
      {Icon && (
        <div className="mx-auto mb-3 flex size-11 items-center justify-center rounded-lg border border-rule bg-navy-700 text-cyan">
          <Icon size={20} aria-hidden />
        </div>
      )}
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      {description && <p className="mx-auto mt-1.5 max-w-md text-sm text-mute">{description}</p>}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <div role="alert" className="mb-4 flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/10 px-4 py-3 text-sm text-[#FCA5A5]">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-bad" aria-hidden />
      <span className="min-w-0 break-words">{error}</span>
    </div>
  );
}
export const ErrorState = ErrorNote;

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-12 text-sm text-mute">
      <span className="size-2 animate-pulse rounded-full bg-cyan" />
      {label}…
    </div>
  );
}
export const LoadingState = Loading;

type BtnKind = "primary" | "secondary" | "danger" | "ghost";
const BTN: Record<BtnKind, string> = {
  primary: "bg-cyan text-navy-950 hover:bg-[#5CE1F0] font-semibold",
  secondary: "border border-rule bg-navy-700 hover:border-mute text-ink font-medium",
  danger: "border border-bad/50 bg-bad/10 text-[#FCA5A5] hover:bg-bad/20 font-medium",
  ghost: "text-mute hover:bg-navy-700/60 hover:text-ink",
};
export function Button({ kind = "secondary", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind }) {
  return (
    <button
      {...p}
      className={`inline-flex items-center justify-center gap-1.5 rounded-md px-3.5 py-2 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${BTN[kind]} ${className}`}
    />
  );
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search…",
  className = "",
}: {
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <div className={`relative ${className}`}>
      <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" aria-hidden />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={`${inputCls} pl-8`}
      />
    </div>
  );
}

export function FilterDropdown({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (val: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <label className="inline-flex items-center gap-2 text-xs text-mute">
      <span className="sr-only sm:not-sr-only">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-rule bg-navy-950 px-2.5 py-2 text-sm text-ink focus:border-cyan focus:outline-none"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function KV({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-[minmax(9rem,auto)_1fr]">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-mute">{k}</dt>
          <dd className="min-w-0 break-words text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export const inputCls =
  "w-full rounded-md border border-rule bg-navy-950 px-3 py-2 text-sm text-ink placeholder:text-faint focus:border-cyan focus:outline-none";
