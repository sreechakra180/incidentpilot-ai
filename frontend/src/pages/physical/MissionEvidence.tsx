import { Empty, Panel, SourceTag } from "../../components/ui";
import { usePoll } from "../../hooks/usePoll";
import { API_ORIGIN, get } from "../../services/api";
import type { InspectionEvidence } from "../../types";
import { fmtTime, humanize } from "../../utils/format";

const OBS_LABEL: Record<string, string> = {
  simulated_observation: "Simulated observation", platform_response: "Platform response", unavailable: "Unavailable",
  actual_sensor_observation: "Actual sensor observation", verified_camera_observation: "Verified camera observation",
};

/** Evidence of one mission. Every item states whether it is simulated, a platform reply or a real observation. */
export default function MissionEvidence({ missionId }: { missionId: number }) {
  const { data } = usePoll(() => get<InspectionEvidence[]>(`/cyberwave/inspection/${missionId}/evidence`), 5000, [missionId]);
  if (!data?.length) return <Empty title="No evidence recorded yet" />;
  return (
    <ul className="flex flex-col gap-2">
      {data.map((e) => (
        <li key={e.id}>
          <Panel className={`p-3 ${e.observation_type === "simulated_observation" ? "hatch" : ""}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium">{e.title}</span>
              <span className="flex items-center gap-2 text-xs">
                <span className="text-faint">{humanize(e.kind)}, {fmtTime(e.created_at)}</span>
                {e.observation_type === "simulated_observation" ? <SourceTag source="simulated" label={OBS_LABEL[e.observation_type]} />
                  : <SourceTag source="cyberwave" label={OBS_LABEL[e.observation_type] ?? humanize(e.observation_type)} />}
              </span>
            </div>
            {e.content && <p className="mt-1 whitespace-pre-wrap text-xs text-mute">{e.content}</p>}
            {e.frame_url && <img src={`${API_ORIGIN}/api${e.frame_url.replace(/^\/api/, "")}`} alt={`Camera frame from the simulated camera twin, mission ${missionId}`}
              className="mt-2 max-h-72 rounded border border-rule" />}
          </Panel>
        </li>
      ))}
    </ul>
  );
}
