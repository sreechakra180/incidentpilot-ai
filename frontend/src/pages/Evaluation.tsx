import type { ReactNode } from "react";
import { ErrorNote, Loading, PageHeader, Panel, Section, SourceTag } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";

interface Acc { "ac@1": number; "ac@3": number; "avg@5": number; cases: number }
interface RealResult {
  dataset: string; system: string; role: "development" | "held_out"; cases: number;
  root_cause: { known_onset: Acc; end_to_end: Acc; by_fault: Record<string, Acc>; baselines: Record<string, Acc> };
  detection: { detection_rate: number; median_time_to_detect_s: number; false_alarm_rate: number };
}
interface Evaluation {
  real: { source: string; citation: string; generated_at: string; results: RealResult[] } | null;
  disclaimer: string;
  results: { service: string; precision: number; recall: number; f1: number; false_positive_rate: number }[];
}

const pct = (v: number) => `${(100 * v).toFixed(1)}%`;
const FAULT: Record<string, string> = { cpu: "CPU hog", mem: "Memory leak", disk: "Disk load", delay: "Network delay", loss: "Packet loss" };

export default function EvaluationPage() {
  const { data, error, loading } = usePoll(() => get<Evaluation>("/ml/evaluation"), 0);
  const real = data?.real?.results ?? [];
  // Held-out first: it is the result that counts.
  const sets = [...real].sort((a, b) => Number(b.role === "held_out") - Number(a.role === "held_out"));
  const rows: [string, (r: RealResult) => ReactNode][] = [
    ["Correct service ranked first", (r) => <strong className="text-ink">{pct(r.root_cause.end_to_end["ac@1"])}</strong>],
    ["Correct service in the top three", (r) => pct(r.root_cause.end_to_end["ac@3"])],
    ["Ranked first by the largest metric change alone (baseline)", (r) => pct(r.root_cause.baselines.max_robust_z["ac@1"])],
    ["In the top three by that baseline", (r) => pct(r.root_cause.baselines.max_robust_z["ac@3"])],
    ["Ranked first without the dependency graph", (r) => pct(r.root_cause.baselines.without_dependency_graph["ac@1"])],
    ["Faults detected", (r) => pct(r.detection.detection_rate)],
    ["Median time to detect", (r) => `${r.detection.median_time_to_detect_s} s`],
    ["Healthy 10-minute periods with a false alarm", (r) => pct(r.detection.false_alarm_rate)],
    ...Object.keys(real[0]?.root_cause.by_fault ?? {}).map((f): [string, (r: RealResult) => ReactNode] =>
      [`Ranked first: ${FAULT[f] ?? f}`, (r) => pct(r.root_cause.by_fault[f]["ac@1"])]),
  ];

  return (
    <>
      <PageHeader title="Model Evaluation"
        intro="How often detection and root-cause analysis are right. Real recorded telemetry and simulator data are reported separately." />
      <ErrorNote error={error} />
      {loading && <Loading />}
      {data?.real && (
        <Section title="Real telemetry (RCAEval RE1)" aside={<SourceTag source="real" label="Recorded from Kubernetes" />}>
          <Panel className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="border-b border-rule text-xs text-mute">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">Measure</th>
                  {sets.map((r) => (
                    <th key={r.dataset} scope="col" className="px-4 py-2.5 font-medium">
                      {r.system}<span className="block font-normal text-faint">{r.role === "held_out" ? "held out, scored once" : "used for tuning"}, {r.cases} faults</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-rule text-mute">
                {rows.map(([label, cell]) => (
                  <tr key={label}><th scope="row" className="px-4 py-2 font-normal">{label}</th>{sets.map((r) => <td key={r.dataset} className="px-4 py-2 tabular-nums">{cell(r)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <p className="mt-2 text-xs text-faint">
            The telemetry is real; the faults were injected on purpose, and the dataset has no logs, releases or Kubernetes state, so those parts of the analysis are not measured here.
            Data: <a className="text-info hover:underline" href={data.real.source} target="_blank" rel="noreferrer">{data.real.citation}</a>.
          </p>
        </Section>
      )}
      {data && (
        <Section title="Simulator data" aside={<SourceTag source="simulated" />} className="mt-6">
          <Panel className="overflow-x-auto" simulated>
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="border-b border-rule text-xs text-mute">
                <tr>{["Service", "Precision", "Recall", "F1", "False positives"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-rule tabular-nums text-mute">
                {data.results.map((r) => (
                  <tr key={r.service}><th scope="row" className="px-4 py-2 font-normal text-ink">{r.service}</th>
                    {[r.precision, r.recall, r.f1, r.false_positive_rate].map((v, i) => <td key={i} className="px-4 py-2">{pct(v)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <p className="mt-2 text-xs text-faint">{data.disclaimer}</p>
        </Section>
      )}
    </>
  );
}
