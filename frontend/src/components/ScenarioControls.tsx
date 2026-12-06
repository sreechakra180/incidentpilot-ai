import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { errorMessage, get, operatorName, post } from "../services/api";
import { Button, inputCls } from "./ui";

interface Scenarios {
  scenarios: { key: string; title: string; description: string; primary_service: string }[];
  state: { active_scenarios: { key: string; title: string; intensity: number }[] };
  physical_fault_active: boolean;
}

/** Demo-only fault injection into the SIMULATED environment. */
export default function ScenarioControls({ filter }: { filter?: (key: string) => boolean }) {
  const toast = useToast();
  const { data, refresh } = usePoll(() => get<Scenarios>("/simulation/scenarios"), 5000);
  const list = (data?.scenarios ?? []).filter((s) => !filter || filter(s.key));
  const [pick, setPick] = useState("");
  const chosen = pick || list[0]?.key || "";
  const active = [
    ...(data?.state.active_scenarios ?? []).filter((a) => a.key !== "rack_thermal_throttling").map((a) => a.title),
    ...(data?.physical_fault_active ? ["Server Rack 04 overheating"] : []),
  ];
  const run = async (path: string, body: object, msg: string) => {
    try {
      await post(path, body);
      toast(msg, "ok");
      refresh();
    } catch (e) {
      toast(errorMessage(e), "bad");
    }
  };
  return (
    <div className="hatch rounded-md border border-dashed border-faint/60 p-4">
      <div className="flex items-start gap-2">
        <FlaskConical size={16} className="mt-0.5 text-mute" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">Demo fault injection</p>
          <p className="text-xs text-mute">Affects the simulated environment only. Detection and investigation then run on their own.</p>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <label className="sr-only" htmlFor="scenario">Scenario</label>
        <select id="scenario" className={`${inputCls} w-auto min-w-0 flex-1`} value={chosen} onChange={(e) => setPick(e.target.value)}>
          {list.map((s) => <option key={s.key} value={s.key}>{s.title}</option>)}
        </select>
        <Button kind="primary" disabled={!chosen}
          onClick={() => run("/simulation/inject", { scenario: chosen, requested_by: operatorName.get() }, "Fault injected into the simulated environment")}>
          Inject fault
        </Button>
        <Button onClick={() => run("/simulation/clear", {}, "Simulated faults cleared")}>Clear all faults</Button>
      </div>
      {list.find((s) => s.key === chosen) && <p className="mt-2 text-xs text-mute">{list.find((s) => s.key === chosen)!.description}</p>}
      <p className="mt-2 text-xs text-faint">{active.length ? `Active: ${active.join(", ")}` : "No simulated faults active."}</p>
    </div>
  );
}
