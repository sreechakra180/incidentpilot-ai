import { ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

export default function LandingFooter() {
  return (
    <footer className="border-t border-rule bg-navy-850/70">
      <div className="w-full px-6 py-12 lg:px-12">
        <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <div className="flex items-center gap-2">
              <ShieldCheck size={18} className="text-cyan" aria-hidden />
              <span className="text-sm font-semibold text-ink">IncidentPilot AI</span>
            </div>
            <p className="mt-2.5 text-xs leading-relaxed text-mute">
              Autonomous AI Site Reliability Engineering &amp; human-gated incident response platform.
            </p>
          </div>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-faint">Product</p>
            <ul className="mt-3 space-y-2 text-xs text-mute">
              <li><Link to="/" className="hover:text-ink">Overview</Link></li>
              <li><Link to="/connections" className="hover:text-ink">Applications</Link></li>
              <li><Link to="/infrastructure" className="hover:text-ink">Infrastructure Monitoring</Link></li>
              <li><Link to="/incidents" className="hover:text-ink">Incident Management</Link></li>
            </ul>
          </div>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-faint">Resources</p>
            <ul className="mt-3 space-y-2 text-xs text-mute">
              <li><a href="#how-it-works" className="hover:text-ink">Documentation</a></li>
              <li><a href="#preview" className="hover:text-ink">Integration Guide</a></li>
              <li><a href="#security" className="hover:text-ink">Security</a></li>
            </ul>
          </div>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-faint">Account</p>
            <ul className="mt-3 space-y-2 text-xs text-mute">
              <li><Link to="/auth" className="hover:text-ink">Sign In</Link></li>
              <li><Link to="/auth?mode=register" className="hover:text-ink">Create Workspace</Link></li>
            </ul>
          </div>
        </div>

        <div className="mt-10 border-t border-rule pt-6 text-xs text-faint">
          &copy; {new Date().getFullYear()} IncidentPilot AI. Built for reliable engineering teams.
        </div>
      </div>
    </footer>
  );
}
