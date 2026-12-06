import { Link } from "react-router-dom";
import { Empty, ErrorNote, Loading, PageHeader, Panel, SourceTag, StatusText } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Verification } from "../types";
import { fmtDateTime, num, pct } from "../utils/format";

export default function VerificationPage() {
  const { data, error, loading } = usePoll(() => get<Verification[]>("/verifications"), 5000);
  return (
    <>
      <PageHeader title="Recovery verification"
        intro="After an approved action runs, fresh samples are re-scored by the anomaly model and compared with the service baseline. An incident resolves only if every check passes." />
      <ErrorNote error={error} />
      {loading && !data ? <Loading /> : data?.length ? (
        <div className="flex flex-col gap-4">
          {data.map((v) => (
            <Panel key={v.id} className={`strip p-4 ${v.recovered ? "border-l-ok" : "border-l-bad"}`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold">
                    <Link to={`/investigation/${v.incident_id}`} className="hover:underline">{v.incident_key ?? `Incident ${v.incident_id}`}</Link>
                    <span className="ml-3"><StatusText status={v.recovered ? "resolved" : "failed"} /></span>
                  </p>
                  <p className="text-xs text-mute">{fmtDateTime(v.created_at)}, service status after: {v.service_status}</p>
                </div>
                <div className="flex items-center gap-4 text-sm">
                  <span><span className="text-mute">Anomaly rate </span>{pct(v.anomaly_rate_before)} to {pct(v.anomaly_rate_after)}</span>
                  <SourceTag source="ml" />
                </div>
              </div>
              <p className="mt-2 text-sm text-mute">{v.details}</p>
              <table className="mt-3 w-full text-left text-xs">
                <thead className="text-faint"><tr><th className="py-1 font-medium">Check</th><th className="font-medium">Before</th><th className="font-medium">After</th><th className="font-medium">Limit</th><th className="font-medium">Result</th></tr></thead>
                <tbody className="divide-y divide-rule">
                  {v.checks.map((c, i) => (
                    <tr key={i}><td className="py-1.5 pr-3">{c.check}</td><td>{num(c.before, 3)}</td><td>{num(c.after, 3)}</td><td>{num(c.limit, 3)}</td>
                      <td className={c.passed ? "text-ok" : "text-bad"}>{c.passed ? "Passed" : "Failed"}</td></tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          ))}
        </div>
      ) : <Empty title="No verifications yet">They run automatically after an approved remediation executes.</Empty>}
    </>
  );
}
