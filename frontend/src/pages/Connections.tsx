import {
  Activity,
  Check,
  CheckCircle2,
  Copy,
  Globe,
  Laptop,
  Plug,
  Server,
  Trash2,
  X,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Button,
  ConnectionStatus,
  EmptyState,
  ErrorNote,
  PageHeader,
  Panel,
  Section,
  inputCls,
} from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { del, errorMessage, get, post } from "../services/api";
import { ago } from "../utils/format";

interface Project {
  id: number;
  name: string;
  environment: string;
}

interface AppConn {
  id: number;
  project_id: number;
  name: string;
  connection_type: string;
  environment: string;
  runtime: string;
  health_url: string | null;
  repo_url: string | null;
  status: string;
  last_latency_ms: number | null;
  last_error: string | null;
  last_heartbeat_at: string | null;
}

interface AppDetailLite {
  application: AppConn;
  agent: {
    agent_id: string;
    hostname: string;
    os_platform: string;
    status: string;
    last_heartbeat_at: string | null;
  } | null;
}

type ActiveFlow = null | "local_wizard" | "infra_form" | "public_form";
type OsType = "windows" | "linux" | "macos";

function CopyCmd({ cmd }: { cmd: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard.writeText(cmd);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };
  return (
    <div className="flex items-center justify-between gap-2 rounded-md border border-rule bg-navy-950 px-3 py-2 font-mono text-xs text-ink">
      <code className="min-w-0 overflow-x-auto whitespace-nowrap">{cmd}</code>
      <button
        type="button"
        onClick={copy}
        aria-label={`Copy ${cmd}`}
        className="shrink-0 rounded p-1 text-mute hover:bg-navy-700 hover:text-ink"
      >
        {copied ? <Check size={14} className="text-ok" /> : <Copy size={14} />}
      </button>
    </div>
  );
}

export default function ConnectionsPage() {
  const toast = useToast();
  const nav = useNavigate();
  const { data: projects } = usePoll(() => get<Project[]>("/projects"), 10000);
  const { data: apps, error, refresh } = usePoll(() => get<AppConn[]>("/apps"), 6000);

  const [flow, setFlow] = useState<ActiveFlow>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Local Wizard State
  const [wizStep, setWizStep] = useState<1 | 2 | 3 | 4 | 5>(1);
  const [projId, setProjId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [env, setEnv] = useState("production");
  const [runtime, setRuntime] = useState("python");
  const [osType, setOsType] = useState<OsType>("windows");
  const [createdApp, setCreatedApp] = useState<AppConn | null>(null);
  const [enrollToken, setEnrollToken] = useState<string | null>(null);
  const [agentDetail, setAgentDetail] = useState<AppDetailLite | null>(null);
  const [verifyOk, setVerifyOk] = useState(false);

  // Public URL State
  const [pubName, setPubName] = useState("");
  const [pubEnv, setPubEnv] = useState("production");
  const [pubRuntime, setPubRuntime] = useState("http");
  const [healthUrl, setHealthUrl] = useState("");
  const [intervalS, setIntervalS] = useState(30);

  // Cloud Infrastructure State
  const [infraKind, setInfraKind] = useState<"prometheus" | "loki" | "opentelemetry" | "github">("prometheus");
  const [infraName, setInfraName] = useState("");
  const [infraUrl, setInfraUrl] = useState("");
  const [infraInterval, setInfraInterval] = useState(30);

  const registerInfra = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProj) {
      setErr("Select or create a project first.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const created = await post<{ id: number }>(`/projects/${activeProj}/integrations`, {
        kind: infraKind,
        name: infraName.trim() || infraKind,
        config: { url: infraUrl.trim() },
        poll_interval_seconds: infraInterval,
      });
      if (infraUrl.trim() && (infraKind === "prometheus" || infraKind === "loki")) {
        const res = await post<{ ok: boolean; message: string }>(`/projects/${activeProj}/integrations/${created.id}/test`, {});
        toast(res.message, res.ok ? "ok" : "bad");
      } else {
        toast("Cloud infrastructure integration saved.", "ok");
      }
      setInfraName("");
      setInfraUrl("");
      setFlow(null);
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const activeProj = projId ?? projects?.[0]?.id ?? null;

  const openLocalWizard = () => {
    setErr(null);
    setWizStep(1);
    setCreatedApp(null);
    setEnrollToken(null);
    setAgentDetail(null);
    setVerifyOk(false);
    setFlow("local_wizard");
  };

  const registerLocalApp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProj) {
      setErr("Select or create a project first.");
      return;
    }
    setErr(null);
    setBusy(true);
    try {
      const app = await post<AppConn>("/apps", {
        project_id: activeProj,
        name: name.trim(),
        connection_type: "local_agent",
        environment: env,
        runtime,
        config: { os: osType },
      });
      setCreatedApp(app);
      try {
        const tok = await post<{ enrollment_token: string }>(`/projects/${activeProj}/agent-enrollment`, {
          application_name: app.name,
          ttl_minutes: 30,
        });
        setEnrollToken(tok.enrollment_token);
      } catch {
        /* token optional if already enrolled */
      }
      refresh();
      setWizStep(2);
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const checkAgentStatus = async () => {
    if (!createdApp) return;
    setBusy(true);
    setErr(null);
    try {
      const detail = await get<AppDetailLite>(`/apps/${createdApp.id}`);
      setAgentDetail(detail);
      setCreatedApp(detail.application);
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const verifyCreatedApp = async () => {
    if (!createdApp) return;
    setBusy(true);
    setErr(null);
    try {
      const res = await post<{ ok: boolean; error?: string; note?: string }>(`/apps/${createdApp.id}/verify`, {});
      await checkAgentStatus();
      refresh();
      if (res.ok) {
        setVerifyOk(true);
        toast(res.note ?? "Connection verified!", "ok");
        setWizStep(5);
      } else {
        setErr(res.error ?? "No verified backend heartbeat yet. Run `incidentpilot monitor` and retry.");
      }
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const registerPublicApp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProj) return;
    setErr(null);
    setBusy(true);
    try {
      await post("/apps", {
        project_id: activeProj,
        name: pubName.trim(),
        connection_type: "public_url",
        environment: pubEnv,
        runtime: pubRuntime,
        health_url: healthUrl.trim(),
        check_interval_seconds: intervalS,
      });
      setPubName("");
      setHealthUrl("");
      setFlow(null);
      toast("Public application registered.", "ok");
      refresh();
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const verify = async (id: number) => {
    try {
      const res = await post<{ ok: boolean; error?: string; note?: string }>(`/apps/${id}/verify`, {});
      toast(res.ok ? (res.note ?? "Connection verified!") : (res.error ?? "Verification failed"), res.ok ? "ok" : "bad");
      refresh();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const remove = async (id: number) => {
    try {
      await del(`/apps/${id}`);
      toast("Application removed.", "ok");
      refresh();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const cliCommands = [
    "pip install incidentpilot-agent",
    "incidentpilot init",
    enrollToken ? `incidentpilot connect --enrollment-token ${enrollToken}` : "incidentpilot connect",
    "incidentpilot monitor",
  ];

  return (
    <>
      <PageHeader
        title="Application Connections"
        intro="Connect your applications and infrastructure to start intelligent monitoring."
      />
      <ErrorNote error={error || err} />

      {/* Three Large Connection Option Cards */}
      <div className="mb-8 grid gap-4 md:grid-cols-3">
        <Panel className={`flex flex-col justify-between p-5 ${flow === "local_wizard" ? "border-cyan" : ""}`}>
          <div>
            <div className="flex items-center justify-between">
              <span className="flex size-10 items-center justify-center rounded-lg bg-cyan/15 text-cyan">
                <Laptop size={20} aria-hidden />
              </span>
              <span className="text-[11px] font-semibold tracking-wider text-faint">OPTION 1</span>
            </div>
            <h2 className="mt-4 text-base font-semibold text-ink">Local Application</h2>
            <p className="mt-1.5 text-sm text-mute">
              Monitor applications running on Windows, Linux and macOS.
            </p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              {["Python", "Node.js", "Java", "Go", "Docker"].map((tech) => (
                <span key={tech} className="rounded border border-rule bg-navy-950 px-2 py-0.5 text-xs text-mute">
                  {tech}
                </span>
              ))}
            </div>
          </div>
          <div className="mt-6 pt-2">
            <Button kind={flow === "local_wizard" ? "primary" : undefined} className="w-full" onClick={openLocalWizard}>
              Connect Local Application
            </Button>
          </div>
        </Panel>

        <Panel className={`flex flex-col justify-between p-5 ${flow === "infra_form" ? "border-ok" : ""}`}>
          <div>
            <div className="flex items-center justify-between">
              <span className="flex size-10 items-center justify-center rounded-lg bg-ok/15 text-ok">
                <Server size={20} aria-hidden />
              </span>
              <span className="text-[11px] font-semibold tracking-wider text-faint">OPTION 2</span>
            </div>
            <h2 className="mt-4 text-base font-semibold text-ink">Cloud Infrastructure</h2>
            <p className="mt-1.5 text-sm text-mute">
              Connect existing observability infrastructure.
            </p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              {["Prometheus", "OpenTelemetry", "Grafana Loki"].map((tech) => (
                <span key={tech} className="rounded border border-rule bg-navy-950 px-2 py-0.5 text-xs text-mute">
                  {tech}
                </span>
              ))}
            </div>
          </div>
          <div className="mt-6 pt-2">
            <Button
              kind={flow === "infra_form" ? "primary" : undefined}
              className="w-full"
              onClick={() => {
                setErr(null);
                setFlow("infra_form");
              }}
            >
              Connect Infrastructure
            </Button>
          </div>
        </Panel>

        <Panel className={`flex flex-col justify-between p-5 ${flow === "public_form" ? "border-pager" : ""}`}>
          <div>
            <div className="flex items-center justify-between">
              <span className="flex size-10 items-center justify-center rounded-lg bg-pager/15 text-pager">
                <Globe size={20} aria-hidden />
              </span>
              <span className="text-[11px] font-semibold tracking-wider text-faint">OPTION 3</span>
            </div>
            <h2 className="mt-4 text-base font-semibold text-ink">Public Application</h2>
            <p className="mt-1.5 text-sm text-mute">
              Monitor publicly accessible applications and APIs.
            </p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              {["Health-check URLs", "API availability", "HTTP latency"].map((tech) => (
                <span key={tech} className="rounded border border-rule bg-navy-950 px-2 py-0.5 text-xs text-mute">
                  {tech}
                </span>
              ))}
            </div>
          </div>
          <div className="mt-6 pt-2">
            <Button
              kind={flow === "public_form" ? "primary" : undefined}
              className="w-full"
              onClick={() => {
                setErr(null);
                setFlow("public_form");
              }}
            >
              Connect Public Application
            </Button>
          </div>
        </Panel>
      </div>

      {/* Dedicated Local Application Setup Wizard */}
      {flow === "local_wizard" && (
        <Section
          title={`Local Application Setup Wizard — Step ${wizStep} of 5`}
          aside={
            <button
              type="button"
              onClick={() => setFlow(null)}
              className="inline-flex items-center gap-1 text-xs text-mute hover:text-ink"
            >
              <X size={14} /> Close
            </button>
          }
          className="mb-8"
        >
          <Panel className="p-5 sm:p-6">
            <div className="mb-6 grid grid-cols-5 gap-2">
              {["App Info", "Install Agent", "Authenticate", "Verify", "Monitor"].map((label, idx) => (
                <div key={label} className="flex flex-col gap-1">
                  <div className={`h-1.5 rounded-full ${wizStep >= idx + 1 ? "bg-cyan" : "bg-navy-700"}`} />
                  <span className={`truncate text-[11px] ${wizStep === idx + 1 ? "font-semibold text-cyan" : "text-faint"}`}>
                    {idx + 1}. {label}
                  </span>
                </div>
              ))}
            </div>

            {wizStep === 1 && (
              <form onSubmit={registerLocalApp} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block text-xs text-mute">
                    Application name
                    <input
                      className={`${inputCls} mt-1.5`}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="checkout-api"
                      required
                    />
                  </label>
                  {projects && projects.length > 0 && (
                    <label className="block text-xs text-mute">
                      Project
                      <select
                        className={`${inputCls} mt-1.5`}
                        value={activeProj ?? ""}
                        onChange={(e) => setProjId(Number(e.target.value))}
                      >
                        {projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.environment})
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <label className="block text-xs text-mute">
                    Environment
                    <select className={`${inputCls} mt-1.5`} value={env} onChange={(e) => setEnv(e.target.value)}>
                      <option value="production">production</option>
                      <option value="staging">staging</option>
                      <option value="development">development</option>
                      <option value="local">local</option>
                    </select>
                  </label>
                  <label className="block text-xs text-mute">
                    Runtime
                    <select className={`${inputCls} mt-1.5`} value={runtime} onChange={(e) => setRuntime(e.target.value)}>
                      <option value="python">Python</option>
                      <option value="nodejs">Node.js</option>
                      <option value="java">Java</option>
                      <option value="go">Go</option>
                      <option value="docker">Docker</option>
                    </select>
                  </label>
                  <label className="block text-xs text-mute sm:col-span-2">
                    Operating system
                    <div className="mt-1.5 grid grid-cols-3 gap-2">
                      {(["windows", "linux", "macos"] as OsType[]).map((os) => (
                        <button
                          key={os}
                          type="button"
                          onClick={() => setOsType(os)}
                          className={`rounded-md border px-3 py-2 text-xs font-medium capitalize ${
                            osType === os ? "border-cyan bg-cyan/10 text-cyan" : "border-rule bg-navy-950 text-mute"
                          }`}
                        >
                          {os === "macos" ? "macOS" : os}
                        </button>
                      ))}
                    </div>
                  </label>
                </div>
                <div className="flex justify-end gap-2 border-t border-rule pt-4">
                  <Button type="button" onClick={() => setFlow(null)}>Cancel</Button>
                  <Button kind="primary" type="submit" disabled={busy}>
                    {busy ? "Registering..." : "Continue to Agent Install"}
                  </Button>
                </div>
              </form>
            )}

            {wizStep === 2 && (
              <div className="space-y-4">
                <p className="text-sm text-mute">
                  Run the following commands in your{" "}
                  <strong className="text-ink">{osType === "macos" ? "macOS" : osType}</strong> terminal:
                </p>
                <div className="space-y-2">
                  {cliCommands.map((cmd) => (
                    <CopyCmd key={cmd} cmd={cmd} />
                  ))}
                </div>
                {enrollToken && (
                  <p className="text-xs text-pager">
                    This one-time enrollment token is displayed once. Do not share it outside this host.
                  </p>
                )}
                <div className="flex justify-between border-t border-rule pt-4">
                  <Button onClick={() => setWizStep(1)}>Back</Button>
                  <Button
                    kind="primary"
                    onClick={() => {
                      setEnrollToken(null);
                      checkAgentStatus();
                      setWizStep(3);
                    }}
                  >
                    Continue to Agent Status
                  </Button>
                </div>
              </div>
            )}

            {wizStep === 3 && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Panel className="bg-navy-950 p-4">
                    <p className="text-xs text-mute">Enrollment Status</p>
                    <div className="mt-1.5">
                      <ConnectionStatus status={agentDetail?.agent ? "connected" : "pending_enrollment"} />
                    </div>
                  </Panel>
                  <Panel className="bg-navy-950 p-4">
                    <p className="text-xs text-mute">Agent ID</p>
                    <p className="mt-1.5 font-mono text-sm text-ink">
                      {agentDetail?.agent?.agent_id ?? "Awaiting enrollment"}
                    </p>
                  </Panel>
                  <Panel className="bg-navy-950 p-4">
                    <p className="text-xs text-mute">Last Heartbeat</p>
                    <p className="mt-1.5 text-sm text-ink">
                      {agentDetail?.agent?.last_heartbeat_at ? ago(agentDetail.agent.last_heartbeat_at) : "None received yet"}
                    </p>
                  </Panel>
                  <Panel className="bg-navy-950 p-4">
                    <p className="text-xs text-mute">Connection Status</p>
                    <div className="mt-1.5">
                      <ConnectionStatus status={createdApp?.status ?? "pending"} />
                    </div>
                  </Panel>
                </div>
                <div className="flex flex-wrap justify-between gap-2 border-t border-rule pt-4">
                  <Button onClick={checkAgentStatus} disabled={busy}>
                    {busy ? "Refreshing..." : "Refresh Agent Status"}
                  </Button>
                  <Button kind="primary" onClick={() => setWizStep(4)}>
                    Continue to Verification
                  </Button>
                </div>
              </div>
            )}

            {wizStep === 4 && (
              <div className="space-y-4">
                <p className="text-sm text-mute">
                  Verify that the backend has received a live heartbeat from{" "}
                  <strong className="text-ink">{createdApp?.name}</strong>.
                </p>
                <div className="flex flex-wrap justify-between gap-2 border-t border-rule pt-4">
                  <Button onClick={() => setWizStep(3)}>Back</Button>
                  <Button kind="primary" onClick={verifyCreatedApp} disabled={busy}>
                    {busy ? "Verifying..." : "Verify Backend Connection"}
                  </Button>
                </div>
              </div>
            )}

            {wizStep === 5 && createdApp && (
              <div className="space-y-4 text-center">
                <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-ok/15 text-ok">
                  <CheckCircle2 size={24} />
                </div>
                <h3 className="text-lg font-semibold text-ink">
                  {verifyOk ? "Monitoring Active" : "Application Registered"}
                </h3>
                <p className="mx-auto max-w-md text-sm text-mute">
                  {createdApp.name} is ready. Open its live monitoring dashboard to inspect CPU, memory, latency, and logs.
                </p>
                <div className="flex justify-center gap-3 pt-2">
                  <Button onClick={() => setFlow(null)}>Stay Here</Button>
                  <Button kind="primary" onClick={() => nav(`/apps/${createdApp.id}`)}>
                    Open Application Monitor
                  </Button>
                </div>
              </div>
            )}
          </Panel>
        </Section>
      )}

      {/* Cloud Infrastructure Inline Form */}
      {flow === "infra_form" && (
        <Section
          title="Connect Cloud Infrastructure"
          aside={
            <button
              type="button"
              onClick={() => setFlow(null)}
              className="inline-flex items-center gap-1 text-xs text-mute hover:text-ink"
            >
              <X size={14} /> Close
            </button>
          }
          className="mb-8"
        >
          <Panel className="p-5 sm:p-6">
            <form onSubmit={registerInfra} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block text-xs text-mute">
                  Infrastructure Type
                  <select
                    className={`${inputCls} mt-1.5`}
                    value={infraKind}
                    onChange={(e) => setInfraKind(e.target.value as typeof infraKind)}
                  >
                    <option value="prometheus">Prometheus</option>
                    <option value="loki">Grafana Loki</option>
                    <option value="opentelemetry">OpenTelemetry</option>
                    <option value="github">GitHub Actions (Deployments)</option>
                  </select>
                </label>
                {projects && projects.length > 0 && (
                  <label className="block text-xs text-mute">
                    Project
                    <select
                      className={`${inputCls} mt-1.5`}
                      value={activeProj ?? ""}
                      onChange={(e) => setProjId(Number(e.target.value))}
                    >
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.environment})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <label className="block text-xs text-mute">
                  Integration Name
                  <input
                    className={`${inputCls} mt-1.5`}
                    value={infraName}
                    onChange={(e) => setInfraName(e.target.value)}
                    placeholder={`prod-${infraKind}`}
                  />
                </label>
                <label className="block text-xs text-mute">
                  Poll Interval (seconds)
                  <input
                    type="number"
                    min={10}
                    max={3600}
                    className={`${inputCls} mt-1.5`}
                    value={infraInterval}
                    onChange={(e) => setInfraInterval(Number(e.target.value))}
                  />
                </label>
              </div>
              <label className="block text-xs text-mute">
                Endpoint URL (for Prometheus / Loki)
                <input
                  className={`${inputCls} mt-1.5`}
                  value={infraUrl}
                  onChange={(e) => setInfraUrl(e.target.value)}
                  placeholder={infraKind === "loki" ? "https://loki.example.com" : "https://prometheus.example.com"}
                />
              </label>
              <div className="flex items-center justify-end gap-2">
                <Button type="button" onClick={() => setFlow(null)}>Cancel</Button>
                <Button kind="primary" type="submit" disabled={busy}>
                  {busy ? "Connecting..." : "Save & Test Infrastructure"}
                </Button>
              </div>
            </form>
          </Panel>
        </Section>
      )}

      {/* Public Application Registration Form */}
      {flow === "public_form" && (
        <Section
          title="Connect Public Application"
          aside={
            <button
              type="button"
              onClick={() => setFlow(null)}
              className="inline-flex items-center gap-1 text-xs text-mute hover:text-ink"
            >
              <X size={14} /> Close
            </button>
          }
          className="mb-8"
        >
          <Panel className="p-5 sm:p-6">
            <form onSubmit={registerPublicApp} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block text-xs text-mute">
                  Application name
                  <input
                    className={`${inputCls} mt-1.5`}
                    value={pubName}
                    onChange={(e) => setPubName(e.target.value)}
                    placeholder="api-gateway"
                    required
                  />
                </label>
                {projects && projects.length > 0 && (
                  <label className="block text-xs text-mute">
                    Project
                    <select
                      className={`${inputCls} mt-1.5`}
                      value={activeProj ?? ""}
                      onChange={(e) => setProjId(Number(e.target.value))}
                    >
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.environment})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <label className="block text-xs text-mute">
                  Environment
                  <select className={`${inputCls} mt-1.5`} value={pubEnv} onChange={(e) => setPubEnv(e.target.value)}>
                    <option value="production">production</option>
                    <option value="staging">staging</option>
                    <option value="development">development</option>
                  </select>
                </label>
                <label className="block text-xs text-mute">
                  Runtime
                  <input
                    className={`${inputCls} mt-1.5`}
                    value={pubRuntime}
                    onChange={(e) => setPubRuntime(e.target.value)}
                    placeholder="http / nodejs / python"
                  />
                </label>
                <label className="block text-xs text-mute">
                  Public health-check URL (SSRF-validated)
                  <input
                    className={`${inputCls} mt-1.5`}
                    value={healthUrl}
                    onChange={(e) => setHealthUrl(e.target.value)}
                    placeholder="https://api.example.com/health"
                    required
                  />
                </label>
                <label className="block text-xs text-mute">
                  Check interval (seconds)
                  <input
                    type="number"
                    min={10}
                    max={3600}
                    className={`${inputCls} mt-1.5`}
                    value={intervalS}
                    onChange={(e) => setIntervalS(Number(e.target.value))}
                  />
                </label>
              </div>
              <div className="flex justify-end gap-2 border-t border-rule pt-4">
                <Button type="button" onClick={() => setFlow(null)}>Cancel</Button>
                <Button kind="primary" type="submit" disabled={busy}>
                  {busy ? "Connecting..." : "Connect Public Application"}
                </Button>
              </div>
            </form>
          </Panel>
        </Section>
      )}

      {/* Connected Applications */}
      <Section title="Connected Applications">
        {(apps ?? []).length === 0 ? (
          <EmptyState
            icon={Plug}
            title="No applications connected yet"
            description="Choose Local Application, Cloud Infrastructure, or Public Application above to start monitoring."
            action={
              <Button kind="primary" onClick={openLocalWizard}>
                Connect Local Application
              </Button>
            }
          />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(apps ?? []).map((a) => (
              <Panel key={a.id} className="flex flex-col justify-between p-4">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <Link to={`/apps/${a.id}`} className="truncate text-base font-semibold text-ink hover:text-cyan">
                      {a.name}
                    </Link>
                    <ConnectionStatus status={a.status} />
                  </div>
                  <p className="mt-1 text-xs text-mute">
                    {a.environment} · {a.runtime} · {a.connection_type}
                  </p>
                  <p className="mt-3 truncate text-xs text-faint">
                    {a.last_error
                      ? `Error: ${a.last_error}`
                      : a.last_latency_ms != null
                        ? `Latency: ${a.last_latency_ms} ms`
                        : a.last_heartbeat_at
                          ? `Last heartbeat ${ago(a.last_heartbeat_at)}`
                          : a.health_url || "Awaiting telemetry"}
                  </p>
                </div>
                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-rule pt-3">
                  <Button onClick={() => verify(a.id)}>
                    <CheckCircle2 size={13} /> Verify
                  </Button>
                  <Link to={`/apps/${a.id}`} className="flex-1">
                    <Button kind="primary" className="w-full">
                      <Activity size={13} /> Monitor
                    </Button>
                  </Link>
                  <Button onClick={() => remove(a.id)} aria-label={`Remove ${a.name}`}>
                    <Trash2 size={13} />
                  </Button>
                </div>
              </Panel>
            ))}
          </div>
        )}
      </Section>
    </>
  );
}
