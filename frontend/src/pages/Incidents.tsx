import { Siren } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import IncidentStrip from "../components/IncidentStrip";
import {
  Button,
  EmptyState,
  ErrorNote,
  FilterDropdown,
  Loading,
  MetricCard,
  PageHeader,
  SearchInput,
} from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { get } from "../services/api";
import type { Incident } from "../types";

const STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "open,investigating,investigated,awaiting_approval,remediating,verifying,remediation_failed", label: "Open" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "resolved", label: "Resolved" },
];

const SEVERITY_OPTIONS = [
  { value: "", label: "All severities" },
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

export default function Incidents() {
  const [status, setStatus] = useState(STATUS_OPTIONS[1].value);
  const [severity, setSeverity] = useState("");
  const [search, setSearch] = useState("");

  const { data, error, loading } = usePoll(
    () => get<Incident[]>("/incidents", { status: status || undefined }),
    5000,
    [status],
  );
  const { data: apps } = usePoll(() => get<{ id: number; status: string }[]>("/apps"), 8000);
  const { data: ov } = usePoll(() => get<{ incidents: { open: number; resolved: number } }>("/dashboard/overview"), 8000);

  const connectedCount = (apps ?? []).length;
  const activeCount = ov?.incidents.open ?? 0;
  const resolvedCount = ov?.incidents.resolved ?? 0;

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data ?? []).filter((inc) => {
      if (severity && inc.severity.toLowerCase() !== severity) return false;
      if (q) {
        const hay = `${inc.key} ${inc.title} ${inc.service ?? ""} ${inc.description ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data, severity, search]);

  return (
    <>
      <PageHeader
        title="Incidents"
        intro="Incidents open automatically when Isolation Forest flags repeated anomalies. Select an incident to inspect AI investigation."
      />

      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Monitoring status"
          value={connectedCount > 0 ? "Active" : "Not started"}
          tone={connectedCount > 0 ? "ok" : undefined}
        />
        <MetricCard label="Connected applications" value={connectedCount} />
        <MetricCard label="Active incidents" value={activeCount} tone={activeCount > 0 ? "bad" : "ok"} />
        <MetricCard label="Resolved incidents" value={resolvedCount} />
      </div>

      {/* Filter Bar */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search incidents by title, key, or service…"
          className="w-full sm:max-w-xs"
        />
        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown label="Severity" value={severity} onChange={setSeverity} options={SEVERITY_OPTIONS} />
          <FilterDropdown label="Status" value={status} onChange={setStatus} options={STATUS_OPTIONS} />
        </div>
      </div>

      <ErrorNote error={error} />

      {loading && !data ? (
        <Loading />
      ) : filtered.length > 0 ? (
        <div className="flex flex-col gap-2.5">
          {filtered.map((i) => (
            <IncidentStrip key={i.id} inc={i} />
          ))}
        </div>
      ) : connectedCount === 0 ? (
        <EmptyState
          icon={Siren}
          title="No incidents yet"
          description="Your applications are healthy or monitoring has not started."
          action={
            <Link to="/connections">
              <Button kind="primary">Connect Application</Button>
            </Link>
          }
        />
      ) : (
        <EmptyState
          icon={Siren}
          title="No matching incidents"
          description={`Monitoring is active across ${connectedCount} connected application(s) with no incidents matching your current filters.`}
        />
      )}
    </>
  );
}
