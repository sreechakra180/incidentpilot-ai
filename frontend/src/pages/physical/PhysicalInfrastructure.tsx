import { Snowflake } from "lucide-react";
import { useState } from "react";
import MetricChart from "../../components/MetricChart";
import ScenarioControls from "../../components/ScenarioControls";
import { Button, ErrorNote, KV, Loading, PageHeader, Panel, Section, SourceTag, StatusText } from "../../components/ui";
import { useToast } from "../../context/ToastContext";
import { usePoll } from "../../hooks/usePoll";
import { errorMessage, get, post } from "../../services/api";
import { ago, num } from "../../utils/format";

export interface Asset {
  id: number; asset_key: string; name: string; kind: string; zone: string; status: string; is_simulated: boolean;
  thresholds: Record<string, [number | null, number | null]>; hosted_services: string[];
  latest: { timestamp: string; temperature: number | null; humidity: number | null; vibration: number | null; equipment_status: string | null; source: string } | null;
}
interface Series { series: { timestamp: string; temperature: number | null; humidity: number | null; vibration: number | null }[] }

/** Temperature → colour for the floor plan (cool teal → amber → coral). */
const heat = (t: number | null | undefined, max = 25) =>
  t == null ? "#152A47" : t <= max ? "#1F5F59" : t <= max + 4 ? "#8A6420" : "#8E2F2D";

export default function PhysicalInfrastructure() {
  const toast = useToast();
  const assets = usePoll(() => get<Asset[]>("/physical/assets"), 5000);
  const [sel, setSel] = useState("rack-04");
  const series = usePoll(() => get<Series>("/physical/telemetry", { asset: sel, minutes: 30 }), 5000, [sel]);
  const list = (assets.data ?? []).filter((a) => a.kind !== "robot");
  const asset = list.find((a) => a.asset_key === sel);
  const halls = ["hall-a", "hall-b"];
  const restore = async () => {
    try { const r = await post<{ restored: boolean }>("/physical/cooling/restore"); toast(r.restored ? "Cooling restored in the simulation" : "No cooling fault was active", "ok"); }
    catch (e) { toast(errorMessage(e), "bad"); }
  };
  return (
    <>
      <PageHeader title="Physical infrastructure"
        intro="Data centre DC1 environmental sensors. No real sensors are attached, so every reading here is simulated and labelled that way."
        actions={<><SourceTag source="simulated" label="Simulated sensors" /><Button onClick={restore}><Snowflake size={14} />Restore cooling</Button></>} />
      <ErrorNote error={assets.error} />
      {assets.loading && !assets.data ? <Loading /> : (
        <div className="grid gap-6 xl:grid-cols-[1fr_24rem]">
          <div className="flex min-w-0 flex-col gap-6">
            <Section title="Floor plan" aside={<span className="text-xs text-mute">Colour shows inlet temperature against the 20 to 25 °C demo range</span>}>
              <Panel className="hatch grid gap-6 p-5 md:grid-cols-2">
                {halls.map((h) => (
                  <div key={h}>
                    <p className="mb-2 text-xs text-mute">{h === "hall-a" ? "Hall A" : "Hall B"}</p>
                    <div className="flex flex-wrap items-end gap-2">
                      {list.filter((a) => a.zone === h).map((a) => (
                        <button key={a.asset_key} onClick={() => setSel(a.asset_key)} aria-pressed={sel === a.asset_key}
                          style={{ background: a.kind === "server_rack" ? heat(a.latest?.temperature, a.thresholds.temperature?.[1] ?? 25) : undefined }}
                          className={`flex flex-col justify-between rounded border px-2 py-1.5 text-left ${a.kind === "server_rack" ? "h-24 w-20" : "h-14 w-28 bg-navy-700"} ${
                            sel === a.asset_key ? "border-pager" : "border-rule hover:border-mute"}`}>
                          <span className="text-xs font-medium leading-tight">{a.name.replace("Server ", "").replace(/ \(Hall .\)/, "")}</span>
                          <span className="text-sm font-semibold">{num(a.latest?.temperature)}°</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </Panel>
            </Section>
            {asset && (
              <Section title={`${asset.name}, last 30 minutes`} aside={<StatusText status={asset.status} />}>
                <div className="grid gap-4 md:grid-cols-3">
                  {(["temperature", "humidity", "vibration"] as const).map((f) => (
                    <Panel key={f} className="hatch p-3">
                      <h3 className="mb-1 text-sm font-medium">{f === "temperature" ? "Temperature °C" : f === "humidity" ? "Humidity %" : "Vibration mm/s"}</h3>
                      <MetricChart data={series.data?.series ?? []} lines={[{ key: f, label: f, color: f === "temperature" ? "#F2B544" : undefined }]}
                        band={asset.thresholds[f] as [number | null, number | null] | undefined} height={150} />
                    </Panel>
                  ))}
                </div>
              </Section>
            )}
          </div>
          <div className="flex flex-col gap-6">
            {asset && (
              <Section title="Selected asset">
                <Panel className="p-4">
                  <KV rows={[
                    ["Asset", asset.name], ["Kind", asset.kind.replace("_", " ")], ["Status", <StatusText status={asset.status} />],
                    ["Temperature", `${num(asset.latest?.temperature)} °C`], ["Humidity", `${num(asset.latest?.humidity)} %`],
                    ["Vibration", `${num(asset.latest?.vibration, 2)} mm/s`], ["Equipment", asset.latest?.equipment_status ?? "—"],
                    ["Hosts", asset.hosted_services.join(", ") || "—"], ["Last reading", ago(asset.latest?.timestamp)],
                  ]} />
                  <p className="mt-2 text-xs text-faint">Expected ranges are configurable demo thresholds, not universal safety standards.</p>
                </Panel>
              </Section>
            )}
            <ScenarioControls filter={(k) => k === "rack_overheating"} />
          </div>
        </div>
      )}
    </>
  );
}
