import ActionCard from "../components/ActionCard";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Section } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Action } from "../types";
import { humanize } from "../utils/format";

interface CatalogItem { action_type: string; title: string; risk_level: string; mutating: boolean; potential_impact: string }

export default function Remediation() {
  const pending = usePoll(() => get<Action[]>("/remediation/actions", { status: "proposed" }), 4000);
  const done = usePoll(() => get<Action[]>("/remediation/actions", { status: "approved,rejected,executing,succeeded,failed", limit: 40 }), 6000);
  const catalog = usePoll(() => get<CatalogItem[]>("/remediation/catalog"), 0);
  const refresh = () => { pending.refresh(); done.refresh(); };
  return (
    <>
      <PageHeader title="Remediation center"
        intro="Agents can only propose actions from a fixed allow-list. Each one needs a named human approval, and changes apply only to simulated demo services." />
      <ErrorNote error={pending.error} />
      <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Section title="Waiting for your decision">
            {pending.loading && !pending.data ? <Loading /> : pending.data?.length
              ? <div className="flex flex-col gap-3">{pending.data.map((a) => <ActionCard key={a.id} action={a} onChange={refresh} />)}</div>
              : <Empty title="Nothing to approve">Proposed actions appear here after an investigation finishes.</Empty>}
          </Section>
          <Section title="Decided and executed">
            {done.data?.length ? <div className="flex flex-col gap-2">{done.data.map((a) => <ActionCard key={a.id} action={a} />)}</div>
              : <p className="text-sm text-mute">No decisions yet.</p>}
          </Section>
        </div>
        <Section title="Allowed actions">
          <Panel className="divide-y divide-rule">
            {(catalog.data ?? []).map((c) => (
              <div key={c.action_type} className="p-3">
                <p className="text-sm font-medium">{humanize(c.action_type)}</p>
                <p className="text-xs text-mute">{humanize(c.risk_level)} risk, {c.mutating ? "changes the system" : "read-only / advisory"}</p>
                <p className="mt-1 text-xs text-faint">{c.potential_impact}</p>
              </div>
            ))}
          </Panel>
          <p className="mt-2 text-xs text-faint">No shell commands exist in this system, and nothing an LLM writes is ever executed.</p>
        </Section>
      </div>
    </>
  );
}
