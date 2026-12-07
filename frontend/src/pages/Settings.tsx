import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, ErrorNote, inputCls, KV, Loading, PageHeader, Panel, Section } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { authStorage, errorMessage, get, operatorName, patch, post } from "../services/api";
import { ago } from "../utils/format";

type Tab = "general" | "organization" | "projects" | "team" | "integrations" | "tokens" | "security" | "audit";

const TABS: { id: Tab; label: string }[] = [
  { id: "general", label: "General" },
  { id: "organization", label: "Organization" },
  { id: "projects", label: "Projects" },
  { id: "team", label: "Team & Roles" },
  { id: "integrations", label: "Integrations" },
  { id: "tokens", label: "API Tokens" },
  { id: "security", label: "Security" },
  { id: "audit", label: "Audit Logs" },
];

interface MeResponse {
  user: { id: number; username: string; email: string; full_name: string; email_verified?: boolean };
  active_organization_id: number | null;
  role: string;
  organizations: { id: number; name: string; slug: string; plan: string; role: string }[];
}
interface Project { id: number; name: string; slug: string; environment: string; remediation_mode: string }
interface Member { id: number; username: string; email: string; role: string }
interface Integration { id: number; kind: string; name: string; enabled: boolean }
interface TokenRow { id: number; name: string; token_prefix: string; created_at: string; revoked_at: string | null }
interface AuditRow { id: number; actor: string; action: string; resource_type: string; resource_id: string; timestamp: string }

export default function SettingsPage() {
  const toast = useToast();
  const nav = useNavigate();
  const [tab, setTab] = useState<Tab>("general");

  const { data: me, error, loading, refresh: refMe } = usePoll(() => get<MeResponse>("/auth/me"), 0);
  const { data: projects, refresh: refProj } = usePoll(() => get<Project[]>("/projects"), 0);
  const activeOrgId = me?.active_organization_id;
  const { data: members, refresh: refMem } = usePoll(
    () => (activeOrgId ? get<Member[]>(`/orgs/${activeOrgId}/members`) : Promise.resolve([])),
    0,
    [activeOrgId],
  );
  const { data: integrations } = usePoll(() => get<Integration[]>("/integrations"), 0);
  const [selectedProjId, setSelectedProjId] = useState<number | null>(null);
  const activeProjId = selectedProjId ?? projects?.[0]?.id ?? null;
  const { data: tokens, refresh: refTok } = usePoll(
    () => (activeProjId ? get<TokenRow[]>(`/projects/${activeProjId}/tokens`) : Promise.resolve([])),
    0,
    [activeProjId],
  );
  const { data: audits } = usePoll(() => get<AuditRow[]>("/audit", { limit: 40 }), 0);

  const [fullNameDraft, setFullNameDraft] = useState<string | null>(null);
  const fullName = fullNameDraft ?? me?.user?.full_name ?? me?.user?.username ?? "";
  const [orgName, setOrgName] = useState("");
  const [projName, setProjName] = useState("");
  const [projEnv, setProjEnv] = useState("production");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("sre_engineer");
  const [tokenName, setTokenName] = useState("");
  const [newToken, setNewToken] = useState<string | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  useEffect(() => {
    if (me?.user) {
      operatorName.set(me.user.username);
    }
  }, [me]);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await patch("/auth/me", { full_name: fullName.trim() });
      toast("Profile updated", "ok");
      refMe();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      toast("New passwords do not match", "bad");
      return;
    }
    try {
      await post("/auth/change-password", { current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      toast("Password updated", "ok");
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const o = await post<{ id: number; name: string }>("/orgs", { name: orgName.trim() });
      authStorage.setOrgId(o.id);
      setOrgName("");
      toast(`Workspace "${o.name}" created`, "ok");
      refMe();
      refProj();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const createProject = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await post("/projects", { name: projName.trim(), environment: projEnv, remediation_mode: "read_only" });
      setProjName("");
      toast("Project registered", "ok");
      refProj();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const toggleProjMode = async (p: Project) => {
    const next = p.remediation_mode === "read_only" ? "enabled" : "read_only";
    try {
      await patch(`/projects/${p.id}`, { remediation_mode: next });
      toast(`Remediation mode set to ${next}`, "ok");
      refProj();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const inviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrgId) return;
    try {
      await post(`/orgs/${activeOrgId}/members`, { email_or_username: inviteEmail.trim(), role: inviteRole });
      setInviteEmail("");
      toast("Member added", "ok");
      refMem();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const createToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProjId) return;
    try {
      const res = await post<{ token: string }>(`/projects/${activeProjId}/tokens`, { name: tokenName.trim(), expires_days: 90 });
      setNewToken(res.token);
      setTokenName("");
      toast("API token created", "ok");
      refTok();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const revokeToken = async (id: number) => {
    if (!activeProjId) return;
    try {
      await post(`/projects/${activeProjId}/tokens/${id}/revoke`, {});
      toast("Token revoked", "ok");
      refTok();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const signOut = async () => {
    try {
      await post("/auth/logout", { refresh_token: authStorage.getRefresh() || undefined });
    } catch {
      /* ignore */
    }
    authStorage.clear();
    nav("/auth");
  };

  return (
    <>
      <PageHeader title="Workspace Settings" intro="Manage your account, organization, projects, team roles, tokens, and audit logs." />
      <ErrorNote error={error} />

      {/* Scrollable Tabs */}
      <div className="mb-6 flex gap-1 overflow-x-auto border-b border-rule pb-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`shrink-0 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
              tab === t.id ? "bg-navy-700 text-cyan" : "text-mute hover:bg-navy-800 hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading && !me ? (
        <Loading />
      ) : (
        <>
          {tab === "general" && me && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Section title="User Profile">
                <Panel className="p-5">
                  <KV
                    rows={[
                      ["Username", me.user.username],
                      ["Email", me.user.email],
                      ["Email status", me.user.email_verified ? "Verified" : "Pending verification"],
                      ["Role", me.role],
                    ]}
                  />
                  <form onSubmit={saveProfile} className="mt-4 flex flex-col gap-3 border-t border-rule pt-4">
                    <label className="text-sm text-mute">
                      Full name
                      <input className={`${inputCls} mt-1.5`} value={fullName} onChange={(e) => setFullNameDraft(e.target.value)} required />
                    </label>
                    <div>
                      <Button kind="primary" type="submit">Save Profile</Button>
                    </div>
                  </form>
                </Panel>
              </Section>
              <Section title="Session">
                <Panel className="flex flex-col gap-3 p-5">
                  <p className="text-sm text-mute">
                    Signed in as <strong className="text-ink">{me.user.username}</strong>.
                  </p>
                  <div>
                    <Button onClick={signOut}>Sign out</Button>
                  </div>
                </Panel>
              </Section>
            </div>
          )}

          {tab === "organization" && me && (
            <Section title="Organizations">
              <Panel className="p-5">
                <form onSubmit={createOrg} className="mb-4 flex flex-wrap gap-2">
                  <input className={`${inputCls} flex-1`} value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="New organization name" required />
                  <Button kind="primary" type="submit">Create Organization</Button>
                </form>
                <ul className="divide-y divide-rule text-sm">
                  {me.organizations.map((o) => (
                    <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                      <div>
                        <p className="font-medium text-ink">{o.name} <span className="text-xs text-mute">({o.slug})</span></p>
                        <p className="text-xs text-faint">Plan: {o.plan} · Role: {o.role}</p>
                      </div>
                      {o.id === me.active_organization_id ? (
                        <span className="rounded-full border border-ok/35 bg-ok/10 px-2.5 py-0.5 text-xs text-ok">Active</span>
                      ) : (
                        <Button onClick={() => { authStorage.setOrgId(o.id); refMe(); refProj(); toast(`Switched to ${o.name}`, "ok"); }}>Switch</Button>
                      )}
                    </li>
                  ))}
                </ul>
              </Panel>
            </Section>
          )}

          {tab === "projects" && (
            <Section title="Projects">
              <Panel className="p-5">
                <form onSubmit={createProject} className="mb-4 flex flex-wrap gap-2">
                  <input className={`${inputCls} flex-1`} value={projName} onChange={(e) => setProjName(e.target.value)} placeholder="Project name" required />
                  <select className="rounded-md border border-rule bg-navy-950 px-3 py-2 text-sm text-ink" value={projEnv} onChange={(e) => setProjEnv(e.target.value)}>
                    <option value="production">production</option>
                    <option value="staging">staging</option>
                    <option value="development">development</option>
                  </select>
                  <Button kind="primary" type="submit">Create Project</Button>
                </form>
                <ul className="divide-y divide-rule text-sm">
                  {(projects ?? []).map((p) => (
                    <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                      <div>
                        <p className="font-medium text-ink">{p.name} <span className="text-xs text-mute">({p.environment})</span></p>
                        <p className="text-xs text-faint">Remediation mode: {p.remediation_mode}</p>
                      </div>
                      <Button onClick={() => toggleProjMode(p)}>
                        {p.remediation_mode === "read_only" ? "Enable Remediation" : "Set Read-Only"}
                      </Button>
                    </li>
                  ))}
                </ul>
              </Panel>
            </Section>
          )}

          {tab === "team" && (
            <Section title="Team & Roles">
              <Panel className="p-5">
                <form onSubmit={inviteMember} className="mb-4 flex flex-wrap gap-2">
                  <input className={`${inputCls} flex-1`} value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="Email or username" required />
                  <select className="rounded-md border border-rule bg-navy-950 px-3 py-2 text-sm text-ink" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
                    <option value="org_admin">org_admin</option>
                    <option value="sre_engineer">sre_engineer</option>
                    <option value="developer">developer</option>
                    <option value="viewer">viewer</option>
                  </select>
                  <Button kind="primary" type="submit">Add Member</Button>
                </form>
                <ul className="divide-y divide-rule text-sm">
                  {(members ?? []).map((m) => (
                    <li key={m.id} className="flex items-center justify-between py-2.5">
                      <div>
                        <p className="font-medium text-ink">{m.username}</p>
                        <p className="text-xs text-faint">{m.email}</p>
                      </div>
                      <span className="rounded border border-rule bg-navy-950 px-2 py-0.5 text-xs text-mute">{m.role}</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            </Section>
          )}

          {tab === "integrations" && (
            <Section title="Configured Integrations" aside={<Button onClick={() => nav("/integrations")}>Open Integrations Center</Button>}>
              <Panel className="p-5">
                {(integrations ?? []).length === 0 ? (
                  <p className="text-sm text-mute">No organization integrations configured yet.</p>
                ) : (
                  <ul className="divide-y divide-rule text-sm">
                    {(integrations ?? []).map((i) => (
                      <li key={i.id} className="flex items-center justify-between py-2.5">
                        <span className="font-medium text-ink">{i.name} <span className="text-xs text-mute">({i.kind})</span></span>
                        <span className={`text-xs ${i.enabled ? "text-ok" : "text-faint"}`}>{i.enabled ? "Enabled" : "Disabled"}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Section>
          )}

          {tab === "tokens" && (
            <Section title="Ingestion API Tokens">
              <Panel className="p-5">
                {projects && projects.length > 0 && (
                  <label className="mb-3 block text-xs text-mute">
                    Project
                    <select
                      className={`${inputCls} mt-1 max-w-xs`}
                      value={activeProjId ?? ""}
                      onChange={(e) => setSelectedProjId(Number(e.target.value))}
                    >
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.environment})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <form onSubmit={createToken} className="mb-4 flex flex-wrap gap-2">
                  <input className={`${inputCls} flex-1`} value={tokenName} onChange={(e) => setTokenName(e.target.value)} placeholder="Token name (e.g. prod-agent)" required />
                  <Button kind="primary" type="submit">Generate Token</Button>
                </form>
                {newToken && (
                  <div className="mb-4 rounded-md border border-pager/50 bg-pager/10 p-3 text-xs">
                    <p className="font-semibold text-pager">Copy this token now—it is shown only once:</p>
                    <code className="mt-1 block break-all font-mono text-ink">{newToken}</code>
                  </div>
                )}
                <ul className="divide-y divide-rule text-sm">
                  {(tokens ?? []).map((t) => (
                    <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <div>
                        <p className="font-medium text-ink">{t.name} <span className="font-mono text-xs text-mute">{t.token_prefix}…</span></p>
                        <p className="text-xs text-faint">Created {ago(t.created_at)}</p>
                      </div>
                      {t.revoked_at ? (
                        <span className="text-xs text-faint">Revoked</span>
                      ) : (
                        <Button kind="danger" onClick={() => revokeToken(t.id)}>Revoke</Button>
                      )}
                    </li>
                  ))}
                </ul>
              </Panel>
            </Section>
          )}

          {tab === "security" && (
            <Section title="Change Password">
              <Panel className="max-w-lg p-5">
                <form onSubmit={changePassword} className="flex flex-col gap-3">
                  <label className="text-sm text-mute">
                    Current password
                    <input type="password" className={`${inputCls} mt-1.5`} value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required />
                  </label>
                  <label className="text-sm text-mute">
                    New password
                    <input type="password" minLength={8} className={`${inputCls} mt-1.5`} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
                  </label>
                  <label className="text-sm text-mute">
                    Confirm new password
                    <input type="password" minLength={8} className={`${inputCls} mt-1.5`} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} required />
                  </label>
                  <div>
                    <Button kind="primary" type="submit">Update Password</Button>
                  </div>
                </form>
              </Panel>
            </Section>
          )}

          {tab === "audit" && (
            <Section title="Security & Audit Logs">
              <Panel className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-rule text-mute">
                    <tr>
                      <th className="px-4 py-2.5">Time</th>
                      <th className="px-4 py-2.5">Actor</th>
                      <th className="px-4 py-2.5">Action</th>
                      <th className="px-4 py-2.5">Resource</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {(audits ?? []).map((a) => (
                      <tr key={a.id}>
                        <td className="whitespace-nowrap px-4 py-2 text-faint">{ago(a.timestamp)}</td>
                        <td className="px-4 py-2 text-ink">{a.actor}</td>
                        <td className="px-4 py-2 font-mono text-cyan">{a.action}</td>
                        <td className="px-4 py-2 text-mute">{a.resource_type}:{a.resource_id}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            </Section>
          )}
        </>
      )}
    </>
  );
}
