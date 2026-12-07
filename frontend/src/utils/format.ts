const parseUtc = (s: string) => new Date(s.endsWith("Z") || s.includes("+") ? s : s + "Z");

export const fmtTime = (s?: string | null) =>
  s ? parseUtc(s).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }) : "—";
export const fmtMinute = (s?: string | null) =>
  s ? parseUtc(s).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false }) : "—";
export const fmtDateTime = (s?: string | null) =>
  s ? parseUtc(s).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) : "—";
export const ago = (s?: string | null) => {
  if (!s) return "—";
  const t = new Date(s.endsWith("Z") || s.includes("+") ? s : s + "Z").getTime();
  const d = Math.max(0, (Date.now() - t) / 1000);
  if (d < 60) return `${Math.round(d)}s ago`;
  if (d < 3600) return `${Math.round(d / 60)}m ago`;
  if (d < 86400) return `${Math.round(d / 3600)}h ago`;
  return `${Math.round(d / 86400)}d ago`;
};
export const num = (v: unknown, digits = 1) =>
  typeof v === "number" && Number.isFinite(v) ? v.toLocaleString(undefined, { maximumFractionDigits: digits }) : "—";
export const pct = (v?: number | null) => (typeof v === "number" ? `${Math.round(v * 100)}%` : "—");
export const humanize = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
export const duration = (sec?: number | null) => {
  if (sec == null) return "—";
  if (sec < 90) return `${Math.round(sec)}s`;
  if (sec < 5400) return `${Math.round(sec / 60)} min`;
  return `${(sec / 3600).toFixed(1)} h`;
};
