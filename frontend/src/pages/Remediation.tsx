import ActionCard from "../components/ActionCard";
import { Empty, ErrorNote, Loading, PageHeader, Section } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Action } from "../types";

export default function Remediation() {
  const pending = usePoll(() => get<Action[]>("/remediation/actions", { status: "proposed" }), 4000);
  const done = usePoll(() => get<Action[]>("/remediation/actions", { status: "approved,rejected,executing,succeeded,failed", limit: 40 }), 6000);
  const refresh = () => { pending.refresh(); done.refresh(); };
  return (
    <>
      <PageHeader title="Remediation center"
        intro="Agents can only propose actions from a fixed allow-list. Each one needs a named human approval." />
      <ErrorNote error={pending.error} />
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
    </>
  );
}
