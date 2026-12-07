import { Activity, CheckCircle2, ShieldAlert } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis } from "recharts";

const CPU_MEM_SERIES = [
  { t: "10:00", cpu: 28, mem: 52 },
  { t: "10:05", cpu: 31, mem: 54 },
  { t: "10:10", cpu: 34, mem: 55 },
  { t: "10:15", cpu: 82, mem: 79 },
  { t: "10:20", cpu: 76, mem: 74 },
  { t: "10:25", cpu: 35, mem: 56 },
  { t: "10:30", cpu: 29, mem: 53 },
];

export default function AnimatedDashboardPreview() {
  return (
    <div className="fade-up rounded-xl border border-rule bg-navy-800/90 p-4 shadow-2xl backdrop-blur-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-2.5">
        <div className="flex items-center gap-2">
          <span className="size-2.5 rounded-full bg-bad/80" />
          <span className="size-2.5 rounded-full bg-pager/80" />
          <span className="size-2.5 rounded-full bg-ok/80" />
          <span className="ml-1 text-xs font-medium text-ink">IncidentPilot SRE Console</span>
        </div>
        <span className="rounded border border-cyan/30 bg-cyan/10 px-2 py-0.5 text-[10px] font-semibold tracking-wider text-cyan">
          ILLUSTRATIVE PRODUCT PREVIEW
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="rounded-lg border border-rule bg-navy-850 p-2.5">
          <p className="text-[11px] text-mute">Infra Health</p>
          <p className="mt-1 flex items-center gap-1.5 text-sm font-semibold text-ok">
            <span className="pulse-dot size-2 rounded-full bg-ok" /> 99.94%
          </p>
        </div>
        <div className="rounded-lg border border-rule bg-navy-850 p-2.5">
          <p className="text-[11px] text-mute">API Latency</p>
          <p className="mt-1 text-sm font-semibold text-ink">42 ms</p>
        </div>
        <div className="rounded-lg border border-rule bg-navy-850 p-2.5">
          <p className="text-[11px] text-mute">Error Rate</p>
          <p className="mt-1 text-sm font-semibold text-pager">0.18%</p>
        </div>
        <div className="rounded-lg border border-rule bg-navy-850 p-2.5">
          <p className="text-[11px] text-mute">Active Incident</p>
          <p className="mt-1 flex items-center gap-1 text-sm font-semibold text-bad">
            <ShieldAlert size={13} /> INC-0142
          </p>
        </div>
      </div>

      <div className="mt-3 rounded-lg border border-rule bg-navy-850 p-3">
        <div className="mb-2 flex items-center justify-between text-xs">
          <span className="font-medium text-ink">CPU &amp; Memory Utilization</span>
          <span className="flex items-center gap-3 text-[11px] text-mute">
            <span className="flex items-center gap-1"><span className="size-2 rounded-full bg-cyan" /> CPU</span>
            <span className="flex items-center gap-1"><span className="size-2 rounded-full bg-electric" /> Memory</span>
          </span>
        </div>
        <div className="h-32 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={CPU_MEM_SERIES} margin={{ top: 4, right: 4, left: 4, bottom: 0 }}>
              <XAxis dataKey="t" stroke="#64748B" fontSize={10} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={{ background: "#070D18", border: "1px solid #24364D", fontSize: 11 }} />
              <Area type="monotone" dataKey="cpu" stroke="#35D6E8" fill="#35D6E8" fillOpacity={0.14} strokeWidth={2} />
              <Area type="monotone" dataKey="mem" stroke="#438BFF" fill="#438BFF" fillOpacity={0.1} strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
        <div className="rounded-lg border border-rule bg-navy-850 p-2.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-medium text-ink">
              <Activity size={13} className="text-cyan" /> AI Investigation
            </span>
            <span className="text-cyan">88%</span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-navy-700">
            <div className="h-full w-[88%] rounded-full bg-cyan" />
          </div>
          <p className="mt-1.5 text-[11px] text-mute">Correlating DB pool metrics + Olostep docs</p>
        </div>

        <div className="rounded-lg border border-rule bg-navy-850 p-2.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-medium text-ink">
              <CheckCircle2 size={13} className="text-ok" /> Recovery Verification
            </span>
            <span className="text-ok">Verified</span>
          </div>
          <p className="mt-2 text-[11px] text-mute">
            Human approved <code className="text-ink">restart_service</code>; latency returned to baseline.
          </p>
        </div>
      </div>
    </div>
  );
}
