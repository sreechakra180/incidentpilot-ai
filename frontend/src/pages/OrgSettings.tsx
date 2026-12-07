import { FolderPlus } from "lucide-react";
import { useState } from "react";
import { Button, ErrorNote, PageHeader, Panel, Section, inputCls } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { authStorage, errorMessage, get, patch, post } from "../services/api";

interface Org { id: number; name: string; slug: string; plan: string; role: string }
interface Project { id: number; name: string; slug: string; environment: string; remediation_mode: string }

export default function OrgSettingsPage() {
  const toast = useToast();
  const { data: orgs, refresh: refOrgs } = usePoll(() => get<Org[]>("/orgs"), 10000);
  const { data: projects, error, refresh: refProj } = usePoll(() => get<Project[]>("/projects"), 10000);
  const [orgName, setOrgName] = useState("");
  const [projName, setProjName] = useState("");
  const [projEnv, setProjEnv] = useState("production");

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const o = await post<Org>("/orgs", { name: orgName });
      authStorage.setOrgId(o.id);
      setOrgName("");
      toast("Organization created and selected.", "ok");
      refOrgs();
      refProj();
    } catch (ex) { toast(errorMessage(ex), "bad"); }
  };

  const createProject = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await post("/projects", { name: projName, environment: projEnv, remediation_mode: "read_only" });
      setProjName("");
      toast("Project registered in read-only remediation mode.", "ok");
      refProj();
    } catch (ex) { toast(errorMessage(ex), "bad"); }
  };

  const toggleMode = async (p: Project) => {
    const next = p.remediation_mode === "read_only" ? "enabled" : "read_only";
    try {
      await patch(`/projects/${p.id}`, { remediation_mode: next });
      toast(`Remediation mode set to ${next}.`, "ok");
      refProj();
    } catch (ex) { toast(errorMessage(ex), "bad"); }
  };

  return (
    <>
      <PageHeader title="Organization & Projects" intro="Manage isolated organizations, application projects, and remediation safety modes." />
      <ErrorNote error={error} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Organizations">
          <Panel className="p-4">
            <form onSubmit={createOrg} className="mb-4 flex gap-2">
              <input className={`${inputCls} flex-1`} value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="New organization name" required />
              <Button kind="primary" type="submit">Create org</Button>
            </form>
            <ul className="divide-y divide-rule text-sm">
              {(orgs ?? []).map((o) => (
                <li key={o.id} className="flex items-center justify-between py-2">
                  <div>
                    <p className="font-medium">{o.name} <span className="text-xs text-mute">({o.slug})</span></p>
                    <p className="text-xs text-faint">Plan: {o.plan} · Role: {o.role}</p>
                  </div>
                  <Button onClick={() => { authStorage.setOrgId(o.id); toast(`Switched to ${o.name}`, "ok"); refProj(); }}>Switch</Button>
                </li>
              ))}
            </ul>
          </Panel>
        </Section>

        <Section title="Registered Projects">
          <Panel className="p-4">
            <form onSubmit={createProject} className="mb-4 flex flex-wrap gap-2">
              <input className={`${inputCls} flex-1`} value={projName} onChange={(e) => setProjName(e.target.value)} placeholder="Application / project name" required />
              <select className={inputCls} value={projEnv} onChange={(e) => setProjEnv(e.target.value)}>
                <option value="production">production</option>
                <option value="staging">staging</option>
                <option value="demo">demo</option>
              </select>
              <Button kind="primary" type="submit"><FolderPlus size={14} /> Register</Button>
            </form>
            <ul className="divide-y divide-rule text-sm">
              {(projects ?? []).map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-2 py-2">
                  <div>
                    <p className="font-medium">{p.name} <span className="text-xs text-mute">({p.environment})</span></p>
                    <p className="text-xs text-faint">Remediation: {p.remediation_mode}</p>
                  </div>
                  <Button onClick={() => toggleMode(p)}>
                    {p.remediation_mode === "read_only" ? "Enable remediation" : "Set read-only"}
                  </Button>
                </li>
              ))}
            </ul>
          </Panel>
        </Section>
      </div>
    </>
  );
}
