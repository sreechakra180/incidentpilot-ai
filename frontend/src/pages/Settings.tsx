import { useState } from "react";
import { Button, ErrorNote, inputCls, KV, Loading, PageHeader, Panel, Section, StatusText } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { get, operatorKey, operatorName } from "../services/api";

interface S {
  environment: string; demo_mode: boolean; tick_seconds: number;
  incident_rules: { min_anomalies: number; window: number; verification_ticks: number };
  integrations: {
    olostep: { configured: boolean; base_url: string; research_enabled: boolean };
    cyberwave: { configured: boolean; base_url: string; control_mode: string; billable_simulation_allowed: boolean;
      live_hardware_allowed: boolean; a2a_enabled: boolean; max_move_m: number; robot_registry_id: string; camera_registry_id: string };
    llm: { configured: boolean; model: string };
  };
  physical_thresholds: { temperature_c: number[]; humidity_pct: number[]; vibration_max_mm_s: number; note: string };
  api_key_required_for_actions: boolean;
  observability: { loki: boolean; otlp: boolean };
}

export default function SettingsPage() {
  const toast = useToast();
  const { data: s, error, loading } = usePoll(() => get<S>("/settings"), 0);
  const [name, setName] = useState(operatorName.get());
  const [key, setKey] = useState(operatorKey.get());
  const yes = (b: boolean) => <StatusText status={b ? "configured" : "not_configured"} />;
  return (
    <>
      <PageHeader title="Settings" intro="Integration credentials live in backend/.env and are never sent to the browser. This page shows only whether they are set." />
      <ErrorNote error={error} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Operator">
          <Panel className="flex flex-col gap-3 p-4">
            <label className="text-sm">Your name in approvals and the audit log
              <input className={`${inputCls} mt-1`} value={name} onChange={(e) => setName(e.target.value)} /></label>
            <label className="text-sm">Operator API key {s?.api_key_required_for_actions ? "(required by this server)" : "(not required by this server)"}
              <input type="password" autoComplete="off" className={`${inputCls} mt-1`} value={key} onChange={(e) => setKey(e.target.value)} />
              <span className="mt-1 block text-xs text-faint">The APP_API_KEY that guards approvals and fault injection. Stored in this browser only.</span></label>
            <div><Button kind="primary" onClick={() => { operatorName.set(name); operatorKey.set(key); toast("Operator settings saved", "ok"); }}>Save operator settings</Button></div>
          </Panel>
        </Section>
        {loading && !s ? <Loading /> : s && (
          <>
            <Section title="Integrations">
              <Panel className="p-4">
                <KV rows={[
                  ["Olostep", yes(s.integrations.olostep.configured)], ["Olostep auto research", s.integrations.olostep.research_enabled ? "On" : "Off"],
                  ["Cyberwave", yes(s.integrations.cyberwave.configured)], ["LLM report writer", yes(s.integrations.llm.configured)],
                  ["LLM model", s.integrations.llm.model], ["Loki log shipping", s.observability.loki ? "On" : "Off"],
                  ["OpenTelemetry export", s.observability.otlp ? "On" : "Off"],
                ]} />
              </Panel>
            </Section>
            <Section title="Robot safety (Cyberwave)">
              <Panel className="p-4">
                <KV rows={[
                  ["Control mode", s.integrations.cyberwave.control_mode], ["Real hardware", s.integrations.cyberwave.live_hardware_allowed ? "Allowed" : "Disabled in code"],
                  ["Billable simulation", s.integrations.cyberwave.billable_simulation_allowed ? "Allowed" : "Not allowed"],
                  ["A2A dispatch", s.integrations.cyberwave.a2a_enabled ? "Enabled" : "Disabled"], ["Max move per mission", `${s.integrations.cyberwave.max_move_m} m`],
                  ["Robot asset", s.integrations.cyberwave.robot_registry_id], ["Camera asset", s.integrations.cyberwave.camera_registry_id],
                ]} />
              </Panel>
            </Section>
            <Section title="Detection rules">
              <Panel className="p-4">
                <KV rows={[
                  ["Environment", s.environment], ["Simulated telemetry", s.demo_mode ? "On" : "Off"], ["Sampling interval", `${s.tick_seconds} s`],
                  ["Open incident after", `${s.incident_rules.min_anomalies} anomalies in ${s.incident_rules.window} samples`],
                  ["Rack temperature range", `${s.physical_thresholds.temperature_c.join(" to ")} °C`],
                  ["Rack humidity range", `${s.physical_thresholds.humidity_pct.join(" to ")} %`],
                  ["Vibration limit", `${s.physical_thresholds.vibration_max_mm_s} mm/s`],
                ]} />
                <p className="mt-2 text-xs text-faint">{s.physical_thresholds.note}</p>
              </Panel>
            </Section>
          </>
        )}
      </div>
    </>
  );
}
