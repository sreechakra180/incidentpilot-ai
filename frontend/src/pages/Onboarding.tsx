import { CheckCircle2, Compass, Globe, Laptop, Server, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, ErrorNote, Panel, inputCls } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { authStorage, errorMessage, get, patch, post } from "../services/api";

interface Org {
  id: number;
  name: string;
  slug: string;
  plan: string;
  role: string;
}

interface Project {
  id: number;
  name: string;
  environment: string;
}

interface CreatedApp {
  id: number;
  name: string;
  connection_type: string;
  status: string;
}

type ConnChoice = "local_agent" | "cloud_infra" | "public_url";

export default function OnboardingPage() {
  const toast = useToast();
  const nav = useNavigate();

  const { data: orgs, refresh: refOrgs } = usePoll(() => get<Org[]>("/orgs"), 0);
  const { data: projects, refresh: refProjects } = usePoll(() => get<Project[]>("/projects"), 0);

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  // Step 1: Workspace
  const [orgName, setOrgName] = useState("");
  const activeOrg = orgs?.[0];

  // Step 2: Application
  const [appName, setAppName] = useState("");
  const [projectId, setProjectId] = useState<number | null>(null);
  const [environment, setEnvironment] = useState("production");
  const [runtime, setRuntime] = useState("python");

  // Step 3: Connection Method
  const [connType, setConnType] = useState<ConnChoice>("local_agent");
  const [healthUrl, setHealthUrl] = useState("");
  const [createdApp, setCreatedApp] = useState<CreatedApp | null>(null);
  const [enrollToken, setEnrollToken] = useState<string | null>(null);
  const [verified, setVerified] = useState(false);

  const selectedProjectId = projectId ?? projects?.[0]?.id ?? null;

  const handleWorkspaceStep = async () => {
    setErr(null);
    if (orgName.trim()) {
      setBusy(true);
      try {
        const created = await post<Org>("/orgs", { name: orgName.trim() });
        authStorage.setOrgId(created.id);
        setOrgName("");
        await refOrgs();
        await refProjects();
        toast(`Workspace "${created.name}" created`, "ok");
      } catch (ex) {
        setErr(errorMessage(ex));
        setBusy(false);
        return;
      } finally {
        setBusy(false);
      }
    }
    setStep(2);
  };

  const handleRegisterAndConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) {
      setErr("No project found in this workspace. Create one in Organization Settings.");
      return;
    }
    setErr(null);
    setBusy(true);
    try {
      const backendType = connType === "public_url" ? "public_url" : "local_agent";
      const app = await post<CreatedApp>("/apps", {
        project_id: selectedProjectId,
        name: appName.trim(),
        connection_type: backendType,
        environment,
        runtime,
        health_url: connType === "public_url" ? healthUrl.trim() : undefined,
      });
      setCreatedApp(app);

      if (connType === "local_agent") {
        try {
          const tok = await post<{ enrollment_token: string }>(`/projects/${selectedProjectId}/agent-enrollment`, {
            application_name: app.name,
            ttl_minutes: 30,
          });
          setEnrollToken(tok.enrollment_token);
        } catch {
          /* enrollment token is optional if user already has ingestion token */
        }
      }
      toast("Application registered", "ok");
      setStep(4);
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const verifyNow = async () => {
    if (!createdApp) return;
    setBusy(true);
    setErr(null);
    try {
      const res = await post<{ ok: boolean; error?: string; note?: string }>(`/apps/${createdApp.id}/verify`, {});
      if (res.ok) {
        setVerified(true);
        toast(res.note ?? "Connection verified!", "ok");
      } else {
        setErr(res.error ?? "Verification pending: no telemetry heartbeat received yet.");
      }
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  };

  const finishOnboarding = async () => {
    localStorage.setItem("incidentpilot.onboarding_done", "true");
    setBusy(true);
    try {
      await patch("/auth/me", { onboarding_completed: true });
    } catch {
      /* ignore */
    } finally {
      setBusy(false);
    }
    nav(createdApp ? `/apps/${createdApp.id}` : "/");
  };

  const skipOnboarding = async () => {
    localStorage.setItem("incidentpilot.onboarding_done", "true");
    setBusy(true);
    try {
      await patch("/auth/me", { onboarding_completed: true });
    } catch {
      /* ignore */
    } finally {
      setBusy(false);
    }
    nav("/");
  };

  return (
    <div className="mx-auto max-w-3xl py-4 sm:py-8">
      <div className="mb-6 text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan/35 bg-cyan/10 px-3 py-1 text-xs font-medium text-cyan">
          <Compass size={13} aria-hidden /> Step {step} of 4
        </span>
        <h1 className="mt-3 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
          Welcome to IncidentPilot AI
        </h1>
        <p className="mt-1.5 text-sm text-mute">
          Your AI-powered on-call engineer. Let&apos;s connect your first application.
        </p>
      </div>

      {/* Progress Bar */}
      <div className="mb-6 grid grid-cols-4 gap-2">
        {[
          { n: 1, label: "Workspace" },
          { n: 2, label: "Application" },
          { n: 3, label: "Connection" },
          { n: 4, label: "Verify & Start" },
        ].map((item) => (
          <div key={item.n} className="flex flex-col gap-1.5">
            <div className={`h-1.5 rounded-full transition-colors ${step >= item.n ? "bg-cyan" : "bg-navy-700"}`} />
            <span className={`text-[11px] font-medium ${step === item.n ? "text-cyan" : step > item.n ? "text-ink" : "text-faint"}`}>
              {item.n}. {item.label}
            </span>
          </div>
        ))}
      </div>

      <ErrorNote error={err} />

      <Panel className="p-5 sm:p-7">
        {step === 1 && (
          <div className="space-y-5">
            <div>
              <h2 className="text-lg font-semibold text-ink">1. Confirm or create your workspace</h2>
              <p className="mt-1 text-sm text-mute">
                Workspaces isolate your applications, telemetry, incidents, and team permissions.
              </p>
            </div>

            {activeOrg && (
              <div className="rounded-lg border border-ok/35 bg-ok/10 p-4">
                <p className="text-xs font-medium text-ok">Active Workspace</p>
                <p className="mt-0.5 text-sm font-semibold text-ink">
                  {activeOrg.name} <span className="font-normal text-mute">({activeOrg.plan} plan)</span>
                </p>
              </div>
            )}

            <label className="block text-sm text-mute">
              {activeOrg ? "Or create a new workspace (optional)" : "Workspace name"}
              <input
                className={`${inputCls} mt-1.5`}
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="e.g. Acme Production SRE"
              />
            </label>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
              <button type="button" onClick={skipOnboarding} className="text-xs text-mute hover:text-ink">
                Skip setup and go to dashboard
              </button>
              <Button kind="primary" disabled={busy} onClick={handleWorkspaceStep}>
                {busy ? "Saving..." : "Continue"}
              </Button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-5">
            <div>
              <h2 className="text-lg font-semibold text-ink">2. Register your first application</h2>
              <p className="mt-1 text-sm text-mute">
                Tell IncidentPilot AI which service or API you want to monitor.
              </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-sm text-mute sm:col-span-2">
                Application name
                <input
                  className={`${inputCls} mt-1.5`}
                  value={appName}
                  onChange={(e) => setAppName(e.target.value)}
                  placeholder="e.g. checkout-api"
                  required
                />
              </label>

              {projects && projects.length > 0 && (
                <label className="block text-sm text-mute">
                  Project
                  <select
                    className={`${inputCls} mt-1.5`}
                    value={selectedProjectId ?? ""}
                    onChange={(e) => setProjectId(Number(e.target.value))}
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.environment})
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <label className="block text-sm text-mute">
                Environment
                <select className={`${inputCls} mt-1.5`} value={environment} onChange={(e) => setEnvironment(e.target.value)}>
                  <option value="production">production</option>
                  <option value="staging">staging</option>
                  <option value="development">development</option>
                  <option value="local">local</option>
                </select>
              </label>

              <label className="block text-sm text-mute sm:col-span-2">
                Runtime
                <select className={`${inputCls} mt-1.5`} value={runtime} onChange={(e) => setRuntime(e.target.value)}>
                  <option value="python">Python</option>
                  <option value="nodejs">Node.js</option>
                  <option value="java">Java</option>
                  <option value="go">Go</option>
                  <option value="docker">Docker</option>
                </select>
              </label>
            </div>

            <div className="flex items-center justify-between gap-3 border-t border-rule pt-4">
              <Button onClick={() => setStep(1)}>Back</Button>
              <Button
                kind="primary"
                disabled={!appName.trim()}
                onClick={() => setStep(3)}
              >
                Continue
              </Button>
            </div>
          </div>
        )}

        {step === 3 && (
          <form onSubmit={handleRegisterAndConnect} className="space-y-5">
            <div>
              <h2 className="text-lg font-semibold text-ink">3. Select connection method</h2>
              <p className="mt-1 text-sm text-mute">
                Choose how IncidentPilot AI will collect telemetry from <strong className="text-ink">{appName}</strong>.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <button
                type="button"
                onClick={() => setConnType("local_agent")}
                className={`rounded-lg border p-4 text-left transition-colors ${
                  connType === "local_agent" ? "border-cyan bg-cyan/10" : "border-rule bg-navy-950/60 hover:border-mute"
                }`}
              >
                <Laptop size={20} className="text-cyan" />
                <p className="mt-2.5 text-sm font-semibold text-ink">Local Application</p>
                <p className="mt-1 text-xs text-mute">Windows, Linux, macOS via incidentpilot-agent.</p>
              </button>

              <button
                type="button"
                onClick={() => setConnType("cloud_infra")}
                className={`rounded-lg border p-4 text-left transition-colors ${
                  connType === "cloud_infra" ? "border-ok bg-ok/10" : "border-rule bg-navy-950/60 hover:border-mute"
                }`}
              >
                <Server size={20} className="text-ok" />
                <p className="mt-2.5 text-sm font-semibold text-ink">Cloud Infrastructure</p>
                <p className="mt-1 text-xs text-mute">Kubernetes, Loki, Elasticsearch, Prometheus or OpenTelemetry.</p>
              </button>

              <button
                type="button"
                onClick={() => setConnType("public_url")}
                className={`rounded-lg border p-4 text-left transition-colors ${
                  connType === "public_url" ? "border-pager bg-pager/10" : "border-rule bg-navy-950/60 hover:border-mute"
                }`}
              >
                <Globe size={20} className="text-pager" />
                <p className="mt-2.5 text-sm font-semibold text-ink">Public Application</p>
                <p className="mt-1 text-xs text-mute">Probe a public API or health-check URL.</p>
              </button>
            </div>

            {connType === "public_url" && (
              <label className="block text-sm text-mute">
                Public health-check URL
                <input
                  className={`${inputCls} mt-1.5`}
                  value={healthUrl}
                  onChange={(e) => setHealthUrl(e.target.value)}
                  placeholder="https://api.example.com/health"
                  required
                />
              </label>
            )}

            <div className="flex items-center justify-between gap-3 border-t border-rule pt-4">
              <Button type="button" onClick={() => setStep(2)}>Back</Button>
              <Button kind="primary" type="submit" disabled={busy}>
                {busy ? "Registering..." : "Register & Continue"}
              </Button>
            </div>
          </form>
        )}

        {step === 4 && createdApp && (
          <div className="space-y-5">
            <div className="flex items-start gap-3">
              <ShieldCheck size={22} className="mt-0.5 shrink-0 text-ok" />
              <div>
                <h2 className="text-lg font-semibold text-ink">4. Verify connection &amp; start monitoring</h2>
                <p className="mt-1 text-sm text-mute">
                  Application <strong className="text-ink">{createdApp.name}</strong> is registered.
                </p>
              </div>
            </div>

            {connType === "local_agent" && (
              <div className="space-y-3 rounded-lg border border-rule bg-navy-950 p-4 text-xs">
                <p className="font-medium text-ink">Run these commands on your host:</p>
                <pre className="overflow-x-auto rounded bg-navy-800 p-3 font-mono text-ink">{`pip install incidentpilot-agent
incidentpilot init
incidentpilot connect${enrollToken ? ` --enrollment-token ${enrollToken}` : ""}
incidentpilot monitor`}</pre>
                {enrollToken && (
                  <p className="text-pager">
                    Copy your one-time enrollment token now—it will not be shown again.
                  </p>
                )}
              </div>
            )}

            {connType === "cloud_infra" && (
              <div className="rounded-lg border border-rule bg-navy-950 p-4 text-xs text-mute">
                Add your Kubernetes, Loki, Elasticsearch or Prometheus connection in{" "}
                <strong className="text-ink">Workspace → Integrations</strong> to begin ingesting metrics and logs.
              </div>
            )}

            {verified && (
              <div className="flex items-center gap-2 rounded-lg border border-ok/35 bg-ok/10 p-3 text-sm text-ok">
                <CheckCircle2 size={16} /> Connection verified and telemetry active.
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
              <Button onClick={verifyNow} disabled={busy}>
                {busy ? "Checking..." : "Verify Connection"}
              </Button>
              <Button kind="primary" onClick={finishOnboarding}>
                Go to Dashboard
              </Button>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
