import { Shield, UserPlus } from "lucide-react";
import { useState } from "react";
import { Button, ErrorNote, PageHeader, Panel, inputCls } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { usePoll } from "../hooks/usePoll";
import { del, errorMessage, get, patch, post } from "../services/api";

interface Member {
  id: number;
  user_id: number;
  username: string;
  email: string | null;
  full_name: string;
  role: string;
}

interface MeShort {
  user: { id: number; username: string };
  role: string;
}

const ROLES = ["org_admin", "sre_engineer", "developer", "viewer"] as const;

export default function TeamPage() {
  const toast = useToast();
  const { data: me } = usePoll(() => get<MeShort>("/auth/me"), 0);
  const { data: members, error, refresh } = usePoll(() => get<Member[]>("/orgs/current/members"), 10000);
  const [ident, setIdent] = useState("");
  const [role, setRole] = useState<(typeof ROLES)[number]>("sre_engineer");

  const isAdmin = me?.role === "org_admin" || me?.role === "super_admin";
  const adminCount = (members ?? []).filter((m) => m.role === "org_admin" || m.role === "super_admin").length;

  const invite = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await post("/orgs/current/members", { email_or_username: ident, role });
      setIdent("");
      toast("Member added.", "ok");
      refresh();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const changeRole = async (m: Member, r: string) => {
    if (m.user_id === me?.user.id && adminCount <= 1 && r !== "org_admin") {
      toast("Cannot demote the only organization admin.", "bad");
      return;
    }
    try {
      await patch(`/orgs/current/members/${m.id}`, { role: r });
      toast("Role updated.", "ok");
      refresh();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  const remove = async (m: Member) => {
    if (m.user_id === me?.user.id) {
      toast("You cannot remove yourself from the organization.", "bad");
      return;
    }
    try {
      await del(`/orgs/current/members/${m.id}`);
      toast("Member removed.", "ok");
      refresh();
    } catch (ex) {
      toast(errorMessage(ex), "bad");
    }
  };

  return (
    <>
      <PageHeader
        title="Team Members"
        intro="Manage organization members and RBAC roles. Only organization admins can invite or modify roles."
      />
      <ErrorNote error={error} />

      {isAdmin ? (
        <Panel className="mb-6 p-4">
          <form onSubmit={invite} className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <input
              className={`${inputCls} flex-1`}
              value={ident}
              onChange={(e) => setIdent(e.target.value)}
              placeholder="Registered email or username"
              required
            />
            <select
              className="rounded-md border border-rule bg-navy-950 px-3 py-2 text-sm text-ink focus:border-cyan focus:outline-none"
              value={role}
              onChange={(e) => setRole(e.target.value as (typeof ROLES)[number])}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <Button kind="primary" type="submit">
              <UserPlus size={14} /> Add member
            </Button>
          </form>
        </Panel>
      ) : me ? (
        <Panel className="mb-6 flex items-center gap-2.5 border-rule bg-navy-800/70 px-4 py-3 text-xs text-mute">
          <Shield size={15} className="shrink-0 text-cyan" aria-hidden />
          <span>
            You have <strong className="text-ink">{me.role}</strong> access. Only <strong className="text-ink">org_admin</strong> users can add members or change roles.
          </span>
        </Panel>
      ) : null}

      <Panel>
        <ul className="divide-y divide-rule text-sm">
          {(members ?? []).length === 0 && (
            <li className="p-6 text-center text-mute">No organization members yet.</li>
          )}
          {(members ?? []).map((m) => {
            const isSelf = m.user_id === me?.user.id;
            const onlyAdmin = isSelf && adminCount <= 1 && m.role === "org_admin";
            return (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <p className="font-medium text-ink">
                    {m.full_name}{" "}
                    <span className="text-xs text-mute">(@{m.username})</span>
                    {isSelf && <span className="ml-2 rounded bg-navy-700 px-1.5 py-0.5 text-[11px] text-cyan">You</span>}
                  </p>
                  <p className="truncate text-xs text-faint">{m.email ?? "no email"}</p>
                </div>
                {isAdmin ? (
                  <div className="flex items-center gap-2">
                    <select
                      className="rounded-md border border-rule bg-navy-950 px-2.5 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none disabled:opacity-50"
                      value={m.role}
                      disabled={onlyAdmin}
                      title={onlyAdmin ? "Cannot demote the only organization admin" : undefined}
                      onChange={(e) => changeRole(m, e.target.value)}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                    <Button disabled={isSelf} onClick={() => remove(m)}>
                      Remove
                    </Button>
                  </div>
                ) : (
                  <span className="rounded border border-rule bg-navy-950 px-2.5 py-1 text-xs text-mute">
                    {m.role}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      </Panel>
    </>
  );
}
