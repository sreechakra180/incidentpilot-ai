import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Button, Dot, Empty, ErrorNote, KV, Loading, PageHeader, Panel, Section, SourceTag, StatusText } from "../../components/ui";
import { useToast } from "../../context/ToastContext";
import { usePoll } from "../../hooks/usePoll";
import { errorMessage, get, post } from "../../services/api";
import { humanize, num } from "../../utils/format";

interface CwStatus {
  configured: boolean; sdk_version: string | null;
  connection: { connected: boolean; status: string; message?: string; workspace?: { name: string; slug: string } | null } | null;
  safety: { control_mode: string; allowed_modes: string[]; billable_simulation_allowed: boolean; live_hardware_allowed: boolean; max_move_m: number; approval_required: boolean; a2a_enabled: boolean };
  usage: { missions_dispatched: number; preview_seconds: number; billable_simulation_seconds: number; estimated_billable_credits: number; credit_rate_source: string };
}
interface Twin { uuid: string; name: string; registry_id: string | null; supported_simulation_backends: string[] | null; environment?: string }
interface Env { uuid: string; name: string; slug: string; has_running_simulation: boolean | null; control_plane_access: string | null; twins: Twin[] }
interface Envs { connected: boolean; message?: string; environments: Env[]; shared_environments?: { name: string; slug: string; twins: number }[]; note?: string }
interface Twins { connected: boolean; selection: { ready: boolean; environment: string | null; robot: Twin | null; camera: Twin | null; instructions?: string[] } | null }
interface Tele { connected: boolean; robot: (Twin & { state: { position: Record<string, number | null>; read_at: string }; battery_level: number | null; robot_status: string; sensor_connected: boolean }) | null; note?: string; message?: string; instructions?: string[]; error?: string }

export default function CyberwaveOverview() {
  const toast = useToast();
  const st = usePoll(() => get<CwStatus>("/cyberwave/status"), 15000);
  const envs = usePoll(() => get<Envs>("/cyberwave/environments"), 30000);
  const twins = usePoll(() => get<Twins>("/cyberwave/twins"), 30000);
  const tele = usePoll(() => get<Tele>("/cyberwave/telemetry"), 15000);
  const [busy, setBusy] = useState(false);
  const s = st.data;
  const recheck = async () => {
    setBusy(true);
    try { await get("/cyberwave/status", { refresh: true }); await get("/cyberwave/environments", { refresh: true }); st.refresh(); envs.refresh(); twins.refresh(); }
    finally { setBusy(false); }
  };
  const provision = async (env: Env) => {
    if (!window.confirm(`Create a Unitree Go2 twin and a standard camera twin in "${env.name}" in your Cyberwave workspace? Existing twins are reused, nothing is duplicated.`)) return;
    try {
      const r = await post<{ created: unknown[]; reused: unknown[] }>("/cyberwave/twins/provision", { confirm: true, environment_uuid: env.uuid });
      toast(`Twins: ${r.created.length} created, ${r.reused.length} reused`, "ok"); recheck();
    } catch (e) { toast(errorMessage(e), "bad"); }
  };
  const sel = twins.data?.selection;
  return (
    <>
      <PageHeader title="Cyberwave overview"
        intro="Digital twins of the inspection robot and camera. Missions run in preview mode against the twin. Real hardware is disabled in code."
        actions={<Button onClick={recheck} disabled={busy}><RefreshCw size={14} />Check connection</Button>} />
      <ErrorNote error={st.error || envs.error} />
      {st.loading && !s ? <Loading /> : s && (
        <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
          <div className="flex min-w-0 flex-col gap-6">
            <Section title="Inspection readiness" aside={<SourceTag source="cyberwave" />}>
              <Panel className="p-4">
                {!s.configured ? <p className="text-sm text-warn">Set CYBERWAVE_API_KEY in backend/.env, then check the connection.</p>
                  : sel?.ready ? (
                    <KV rows={[["Environment", sel.environment], ["Robot twin", sel.robot?.name], ["Camera twin", sel.camera?.name ?? "None. Missions run without camera evidence."]]} />
                  ) : (
                    <div className="text-sm">
                      <p className="flex items-center gap-2"><Dot status="awaiting_approval" /> Not ready: no Unitree Go2 twin in your own workspace.</p>
                      <ol className="mt-2 flex list-decimal flex-col gap-1.5 pl-5 text-mute">{(sel?.instructions ?? []).slice(1).map((x, i) => <li key={i}>{x}</li>)}</ol>
                    </div>
                  )}
              </Panel>
            </Section>
            <Section title="Your environments" aside={<span className="text-xs text-mute">{envs.data?.shared_environments?.length ?? 0} shared environments visible, never used</span>}>
              {envs.data?.environments?.length ? (
                <div className="flex flex-col gap-2">
                  {envs.data.environments.map((e) => (
                    <Panel key={e.uuid} className="p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div><p className="text-sm font-semibold">{e.name}</p><p className="text-xs text-faint">{e.slug}</p></div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs text-mute">{e.has_running_simulation ? "Simulation running" : "No simulation running"}</span>
                          {!e.twins.some((t) => t.registry_id === "unitree/go2") && <Button onClick={() => provision(e)}>Add Go2 and camera twins</Button>}
                        </div>
                      </div>
                      {e.twins.length ? (
                        <ul className="mt-2 flex flex-wrap gap-2">{e.twins.map((t) => (
                          <li key={t.uuid} className="rounded border border-rule px-2 py-1 text-xs">{t.name}<span className="ml-1.5 text-faint">{t.registry_id ?? ""}</span></li>))}</ul>
                      ) : <p className="mt-2 text-xs text-mute">No twins in this environment.</p>}
                    </Panel>
                  ))}
                </div>
              ) : <Empty title={envs.data?.connected === false ? "Not connected" : "No environments in your workspace"}>{envs.data?.message}</Empty>}
            </Section>
            <Section title="Robot twin telemetry" aside={<SourceTag source="cyberwave" label="Twin state, simulated" />}>
              <Panel className="hatch p-4">
                {tele.data?.robot ? (
                  <KV rows={[
                    ["Position", ["x", "y", "z"].map((k) => `${k} ${num(tele.data!.robot!.state.position[k], 3)}`).join(", ")],
                    ["Battery", tele.data.robot.battery_level == null ? "Not reported by Cyberwave" : `${tele.data.robot.battery_level}%`],
                    ["Robot status", humanize(tele.data.robot.robot_status)], ["Sensor status reachable", tele.data.robot.sensor_connected ? "Yes" : "No"],
                  ]} />
                ) : <p className="text-sm text-mute">{tele.data?.error ?? tele.data?.message ?? "No robot twin selected yet."}</p>}
                <p className="mt-2 text-xs text-faint">{tele.data?.note ?? "Digital-twin state is a simulated observation, not a real-world reading."}</p>
              </Panel>
            </Section>
          </div>
          <div className="flex flex-col gap-6">
            <Section title="Connection">
              <Panel className="p-4">
                <KV rows={[
                  ["Status", <StatusText status={s.connection?.status ?? (s.configured ? "unknown" : "not_configured")} />],
                  ["Workspace", s.connection?.workspace?.name ?? "—"], ["SDK", s.sdk_version ? `cyberwave ${s.sdk_version}` : "Not installed"],
                ]} />
                {s.connection?.message && <p className="mt-2 text-xs text-[#F8B4B2]">{s.connection.message}</p>}
              </Panel>
            </Section>
            <Section title="Safety limits">
              <Panel className="p-4">
                <KV rows={[
                  ["Mode", s.safety.control_mode], ["Allowed modes", s.safety.allowed_modes.join(", ")],
                  ["Real hardware", "Disabled"], ["Billable simulation", s.safety.billable_simulation_allowed ? "Allowed" : "Not allowed"],
                  ["Human approval", "Required for every mission"], ["Max move", `${s.safety.max_move_m} m`],
                ]} />
              </Panel>
            </Section>
            <Section title="Usage this session">
              <Panel className="p-4">
                <KV rows={[
                  ["Missions dispatched", s.usage.missions_dispatched], ["Preview time", `${s.usage.preview_seconds} s`],
                  ["Billable simulation", `${s.usage.billable_simulation_seconds} s`], ["Estimated credits", s.usage.estimated_billable_credits],
                ]} />
                <p className="mt-2 text-xs text-faint">{s.usage.credit_rate_source}</p>
              </Panel>
            </Section>
          </div>
        </div>
      )}
    </>
  );
}
