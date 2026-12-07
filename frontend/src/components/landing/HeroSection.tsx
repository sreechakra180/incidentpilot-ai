import { ArrowRight, CheckCircle2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "../ui";
import AnimatedDashboardPreview from "./AnimatedDashboardPreview";

export default function HeroSection() {
  return (
    <section id="platform" className="w-full px-6 pb-14 pt-10 lg:px-12 lg:pb-18 lg:pt-14">
      <div className="grid items-center gap-10 lg:grid-cols-[1.05fr_1fr]">
        <div className="fade-up">
          <span className="inline-flex items-center gap-2 rounded-full border border-cyan/30 bg-cyan/10 px-3 py-1 text-[11px] font-semibold tracking-wider text-cyan">
            <span className="pulse-dot size-1.5 rounded-full bg-cyan" />
            AUTONOMOUS AI SRE PLATFORM
          </span>

          <h1 className="mt-5 text-4xl font-bold tracking-tight text-ink sm:text-6xl">
            IncidentPilot <span className="text-cyan">AI</span>
          </h1>
          <p className="mt-3 text-xl font-semibold leading-snug tracking-tight text-ink/90 sm:text-2xl">
            Your infrastructure never sleeps.
            <span className="block text-mute">Neither should your AI on-call engineer.</span>
          </p>

          <p className="mt-5 max-w-xl text-base leading-relaxed text-mute">
            IncidentPilot AI detects anomalies, investigates production incidents, identifies root causes and recommends
            safe remediation before small failures become major outages.
          </p>

          <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:items-center">
            <Link to="/auth?mode=register" className="w-full sm:w-auto">
              <Button kind="primary" className="w-full px-5 py-2.5 text-sm sm:w-auto">
                Start Monitoring Free <ArrowRight size={15} />
              </Button>
            </Link>
            <a href="#features" className="w-full sm:w-auto">
              <Button className="w-full px-5 py-2.5 text-sm sm:w-auto">Explore Platform</Button>
            </a>
          </div>

          <div className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs font-medium text-mute">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 size={14} className="text-ok" /> ML-Powered Detection
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 size={14} className="text-cyan" /> Multi-Agent RCA
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 size={14} className="text-pager" /> Human-Safe Remediation
            </span>
          </div>
        </div>

        <AnimatedDashboardPreview />
      </div>
    </section>
  );
}
