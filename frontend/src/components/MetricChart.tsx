import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtTime } from "../utils/format";

export const SERIES_COLORS = ["#6FA8F5", "#3CC3A4", "#F2B544", "#B79CF5", "#EF5F5B", "#5FD0E8", "#F08A4B"];

interface Props {
  data: Record<string, unknown>[];
  lines: { key: string; label: string; color?: string }[];
  height?: number;
  unit?: string;
  band?: [number | null, number | null]; // expected range, drawn as a soft band
  anomalyKey?: string; // boolean field marking anomalous points
}

export default function MetricChart({ data, lines, height = 200, unit, band, anomalyKey }: Props) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#1D3150" strokeDasharray="2 4" vertical={false} />
        <XAxis dataKey="timestamp" tickFormatter={(v) => fmtTime(v)} stroke="#5A6E89" fontSize={11} minTickGap={40} tickLine={false} />
        <YAxis stroke="#5A6E89" fontSize={11} tickLine={false} axisLine={false} unit={unit} width={56} />
        {band && <ReferenceArea y1={band[0] ?? undefined} y2={band[1] ?? undefined} fill="#3CC3A4" fillOpacity={0.07} stroke="none" />}
        <Tooltip
          contentStyle={{ background: "#0A1628", border: "1px solid #1D3150", borderRadius: 6, fontSize: 12 }}
          labelFormatter={(v) => fmtTime(String(v))}
          formatter={(v, n) => [typeof v === "number" ? `${v.toFixed(2)}${unit ?? ""}` : String(v), n]}
        />
        {lines.map((l, i) => (
          <Line
            key={l.key} type="monotone" dataKey={l.key} name={l.label} stroke={l.color ?? SERIES_COLORS[i % SERIES_COLORS.length]}
            strokeWidth={1.6} isAnimationActive={false} connectNulls
            dot={anomalyKey ? (p: { cx?: number; cy?: number; payload?: Record<string, unknown>; index?: number }) =>
              p.payload?.[anomalyKey] && p.cx != null && p.cy != null
                ? <circle key={p.index} cx={p.cx} cy={p.cy} r={3.2} fill="#EF5F5B" stroke="#0A1628" />
                : <g key={p.index} /> : false}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
