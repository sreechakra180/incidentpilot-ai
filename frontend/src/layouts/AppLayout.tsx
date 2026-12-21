import {
  Activity,
  Boxes,
  ClipboardCheck,
  Cpu,
  FileSearch,
  Gauge,
  HelpCircle,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Server,
  Settings,
  ShieldCheck,
  Siren,
  Target,
  Thermometer,
  User,
  Users,
  Wrench,
  X,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { Dot } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { authStorage, get, post } from "../services/api";
import { ago } from "../utils/format";

type NavItem = [string, string, LucideIcon];

const CORE_GROUPS: [string, NavItem[]][] = [
  [
    "OPERATIONS",
    [
      ["/", "Overview", LayoutDashboard],
      ["/connections", "Applications", Plug],
      ["/infrastructure", "Infrastructure", Gauge],
      ["/incidents", "Incidents", Siren],
      ["/investigation", "AI Investigation", FileSearch],
      ["/remediation", "Remediation", Wrench],
      ["/verification", "Recovery Verification", ClipboardCheck],
      ["/evaluation", "Model Evaluation", Target],
    ],
  ],
  [
    "WORKSPACE",
    [
      ["/integrations", "Integrations", Server],
      ["/team", "Team Members", Users],
    ],
  ],
];

const PHYSICAL_GROUP: [string, NavItem[]] = [
  "PHYSICAL OPERATIONS",
  [
    ["/physical/infrastructure", "Physical Infrastructure", Thermometer],
    ["/physical/inspection", "Robot Inspection", Boxes],
    ["/physical/investigation", "Physical Investigation", Cpu],
    ["/physical/history", "Inspection History", History],
  ],
];

interface Health {
  status: string;
  dependencies: Record<string, string>;
  monitoring: { running: boolean; ticks: number; last_tick: string | null };
}

interface MeShort {
  user: { username: string; email: string; full_name: string };
  role: string;
}

interface SettingsFlags {
  integrations?: { cyberwave?: { configured?: boolean } };
}

export default function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const nav = useNavigate();

  const { data: health, error: healthErr } = usePoll(() => get<Health>("/health"), 5000);
  const { data: me } = usePoll(() => get<MeShort>("/auth/me"), 0);
  const { data: srvSettings } = usePoll(() => get<SettingsFlags>("/settings"), 0);

  const cyberwaveEnabled =
    import.meta.env.VITE_SHOW_PHYSICAL === "true" &&
    Boolean(srvSettings?.integrations?.cyberwave?.configured);
  const groups = cyberwaveEnabled ? [...CORE_GROUPS, PHYSICAL_GROUP] : CORE_GROUPS;
  const deps = health?.dependencies ?? {};

  const doLogout = async () => {
    try {
      await post("/auth/logout", { refresh_token: authStorage.getRefresh() || undefined });
    } catch {
      /* ignore */
    }
    authStorage.clear();
    nav("/welcome");
  };

  const renderNav = (isCollapsed: boolean) => (
    <div className="flex flex-1 flex-col justify-between overflow-y-auto px-2.5 py-4">
      <nav aria-label="Main" className="flex flex-col gap-5">
        {groups.map(([group, items]) => (
          <div key={group}>
            {!isCollapsed && (
              <p className="px-2.5 pb-1.5 text-[11px] font-semibold tracking-wider text-faint">
                {group}
              </p>
            )}
            <ul className="flex flex-col gap-0.5">
              {items.map(([to, label, Icon]) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={to === "/"}
                    title={isCollapsed ? label : undefined}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) =>
                      `flex items-center gap-2.5 rounded-md text-sm transition-colors ${isActive
                        ? "bg-navy-700 font-medium text-ink shadow-[inset_3px_0_0_var(--color-cyan)]"
                        : "text-mute hover:bg-navy-700/50 hover:text-ink"
                      } ${isCollapsed ? "justify-center px-2 py-2.5" : "px-2.5 py-2"}`
                    }
                  >
                    <Icon size={isCollapsed ? 21 : 17} className="shrink-0" aria-hidden />
                    {!isCollapsed && <span className="truncate">{label}</span>}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="mt-6 border-t border-rule pt-3">
        <ul className="flex flex-col gap-0.5">
          <li>
            <NavLink
              to="/settings"
              title={isCollapsed ? "Settings" : undefined}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md text-sm transition-colors ${isActive
                  ? "bg-navy-700 font-medium text-ink shadow-[inset_3px_0_0_var(--color-cyan)]"
                  : "text-mute hover:bg-navy-700/50 hover:text-ink"
                } ${isCollapsed ? "justify-center px-2 py-2.5" : "px-2.5 py-2"}`
              }
            >
              <Settings size={isCollapsed ? 21 : 17} className="shrink-0" aria-hidden />
              {!isCollapsed && <span>Settings</span>}
            </NavLink>
          </li>
          <li>
            <button
              type="button"
              title={isCollapsed ? "Help & Documentation" : undefined}
              onClick={() => {
                setMobileOpen(false);
                setHelpOpen(true);
              }}
              className={`flex w-full items-center gap-2.5 rounded-md text-sm text-mute transition-colors hover:bg-navy-700/50 hover:text-ink ${isCollapsed ? "justify-center px-2 py-2.5" : "px-2.5 py-2"
                }`}
            >
              <HelpCircle size={isCollapsed ? 21 : 17} className="shrink-0" aria-hidden />
              {!isCollapsed && <span>Help &amp; Docs</span>}
            </button>
          </li>
        </ul>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen w-full overflow-hidden bg-navy-950 text-ink">
      {/* Desktop Sidebar */}
      <aside
        className={`hidden h-full shrink-0 flex-col border-r border-rule bg-sidebar transition-[width] duration-200 lg:flex ${collapsed ? "w-16" : "w-60"
          }`}
      >
        <div className="flex h-full flex-col">
          <div className={`flex items-center border-b border-rule px-3 py-4 ${collapsed ? "justify-center" : "justify-between"}`}>
            {!collapsed && <Brand />}
            <button
              type="button"
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              onClick={() => setCollapsed((c) => !c)}
              className="rounded-md p-1.5 text-mute hover:bg-navy-700 hover:text-ink"
            >
              {collapsed ? <PanelLeftOpen size={20} /> : <PanelLeftClose size={17} />}
            </button>
          </div>
          {renderNav(collapsed)}
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
            aria-hidden
          />
          <aside className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-rule bg-sidebar">
            <div className="flex items-center justify-between border-b border-rule px-4 py-3.5">
              <Brand />
              <button
                type="button"
                aria-label="Close menu"
                onClick={() => setMobileOpen(false)}
                className="rounded-md p-1.5 text-mute hover:bg-navy-700 hover:text-ink"
              >
                <X size={18} />
              </button>
            </div>
            {renderNav(false)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-y-auto overflow-x-hidden">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-rule bg-sidebar/95 px-4 py-2.5 backdrop-blur-sm lg:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileOpen(true)}
              className="rounded-md border border-rule bg-navy-800 p-1.5 text-ink hover:bg-navy-700 lg:hidden"
            >
              <Menu size={18} />
            </button>
            <div className="flex items-center gap-2 lg:hidden">
              <ShieldCheck size={18} className="text-cyan" aria-hidden />
              <span className="text-sm font-semibold tracking-tight">IncidentPilot AI</span>
            </div>

            <div className="hidden flex-wrap items-center gap-x-4 gap-y-1 text-xs text-mute sm:flex">
              {healthErr ? (
                <span className="flex items-center gap-1.5 text-bad">
                  <Dot status="down" /> Backend unreachable
                </span>
              ) : (
                <span className="flex items-center gap-1.5">
                  <Dot status={health?.monitoring.running ? "running" : "degraded"} pulse={health?.monitoring.running} />
                  {health?.monitoring.running
                    ? `Monitoring live · ${ago(health.monitoring.last_tick)}`
                    : "Monitoring paused"}
                </span>
              )}
              {Object.entries(deps).slice(0, 4).map(([k, v]) => (
                <span key={k} className="hidden items-center gap-1.5 xl:flex" title={`${k}: ${v}`}>
                  <Dot status={v === "memory_fallback" ? "degraded" : v} />
                  <span>{k === "llm" ? "LLM" : k[0].toUpperCase() + k.slice(1)}</span>
                </span>
              ))}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <Link
              to="/connections"
              className="hidden items-center gap-1.5 rounded-md border border-rule bg-navy-800 px-2.5 py-1.5 text-xs font-medium text-ink hover:border-cyan/60 sm:inline-flex"
            >
              <Activity size={13} className="text-cyan" aria-hidden />
              Connect App
            </Link>

            <div className="flex items-center gap-2.5 border-l border-rule pl-3">
              <Link
                to="/settings"
                title={me ? `${me.user.full_name} (${me.user.email})` : "User Profile"}
                className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-navy-800"
              >
                <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-navy-800 text-cyan">
                  <User size={14} aria-hidden />
                </span>
                <div className="hidden max-w-[180px] text-left md:block">
                  <p className="truncate text-xs font-medium leading-tight text-ink">
                    {me?.user.full_name || me?.user.username || "Account"}
                  </p>
                  <p className="truncate text-[11px] leading-tight text-faint">
                    {me?.user.email || "Signed in"}
                  </p>
                </div>
              </Link>
              <button
                type="button"
                onClick={doLogout}
                title="Sign out"
                aria-label="Sign out"
                className="inline-flex items-center justify-center rounded-md border border-rule bg-navy-800 p-2 text-mute transition-colors hover:border-bad/40 hover:bg-bad/10 hover:text-bad"
              >
                <LogOut size={15} aria-hidden />
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-6">
          <Outlet />
        </main>
      </div>

      {/* Help & Documentation Modal */}
      {helpOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4">
          <div className="w-full max-w-lg rounded-lg border border-rule bg-navy-800 p-6 shadow-xl">
            <div className="flex items-center justify-between border-b border-rule pb-3">
              <h2 className="text-base font-semibold text-ink">IncidentPilot AI — Quick Guide</h2>
              <button
                type="button"
                aria-label="Close help"
                onClick={() => setHelpOpen(false)}
                className="rounded p-1 text-mute hover:bg-navy-700 hover:text-ink"
              >
                <X size={16} />
              </button>
            </div>
            <div className="mt-4 space-y-3 text-sm text-mute">
              <p>
                <strong className="text-ink">1. Connect Application:</strong> Register a local agent, cloud observability source, or public health URL under{" "}
                <Link to="/connections" onClick={() => setHelpOpen(false)} className="text-cyan hover:underline">
                  Applications
                </Link>.
              </p>
              <p>
                <strong className="text-ink">2. Monitor &amp; Detect:</strong> Real telemetry is evaluated by Isolation Forest anomaly detection.
              </p>
              <p>
                <strong className="text-ink">3. AI Investigation:</strong> LangGraph correlates logs, metrics, and Olostep documentation to produce root-cause hypotheses.
              </p>
              <p>
                <strong className="text-ink">4. Human-Gated Remediation:</strong> Review and approve recommended actions before execution and recovery verification.
              </p>
            </div>
            <div className="mt-5 flex justify-end gap-2 border-t border-rule pt-4">
              <Link to="/onboarding" onClick={() => setHelpOpen(false)} className="rounded-md border border-rule bg-navy-700 px-3 py-1.5 text-xs font-medium text-ink hover:border-mute">
                Open Setup Wizard
              </Link>
              <button
                type="button"
                onClick={() => setHelpOpen(false)}
                className="rounded-md bg-cyan px-3.5 py-1.5 text-xs font-semibold text-navy-950 hover:bg-[#5CE1F0]"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-cyan/15 text-cyan">
        <ShieldCheck size={18} aria-hidden />
      </span>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold leading-tight tracking-tight text-ink">INCIDENTPILOT AI</p>
        <p className="truncate text-[11px] text-faint">On-call SRE copilot</p>
      </div>
    </Link>
  );
}
