import { Activity, Bot, CheckCircle2, FileSearch, Globe, ShieldCheck } from "lucide-react";
import FeatureCard from "../components/landing/FeatureCard";
import HeroSection from "../components/landing/HeroSection";
import IncidentWorkflowAnimation from "../components/landing/IncidentWorkflowAnimation";
import LandingFooter from "../components/landing/LandingFooter";
import LandingNavbar from "../components/landing/LandingNavbar";
import ProductPreview from "../components/landing/ProductPreview";
import SecuritySection from "../components/landing/SecuritySection";

const FEATURES = [
  {
    icon: Activity,
    title: "ML-Powered Anomaly Detection",
    description: "Isolation Forest identifies abnormal infrastructure behavior across CPU, memory, latency, error rate, and DB connections.",
    accent: "text-cyan bg-cyan/10 border-cyan/25",
  },
  {
    icon: Bot,
    title: "Multi-Agent Investigation",
    description: "LangGraph coordinates specialized agents for monitoring, investigation, root-cause analysis, and security checks.",
    accent: "text-electric bg-electric/10 border-electric/25",
  },
  {
    icon: Globe,
    title: "External Knowledge Intelligence",
    description: "Olostep retrieves relevant official technical documentation and source URLs to support investigation findings.",
    accent: "text-ok bg-ok/10 border-ok/25",
  },
  {
    icon: FileSearch,
    title: "Evidence-Grounded RCA",
    description: "Clearly separates confirmed telemetry evidence from hypotheses and assumptions with transparent confidence scores.",
    accent: "text-cyan bg-cyan/10 border-cyan/25",
  },
  {
    icon: ShieldCheck,
    title: "Human-Safe Remediation",
    description: "Allowlisted remediation actions require explicit human approval—never arbitrary AI-generated shell commands.",
    accent: "text-pager bg-pager/10 border-pager/25",
  },
  {
    icon: CheckCircle2,
    title: "Recovery Verification",
    description: "Compares infrastructure metrics before and after remediation to confirm your system actually stabilized.",
    accent: "text-ok bg-ok/10 border-ok/25",
  },
];

export default function WelcomePage() {
  return (
    <div className="min-h-screen bg-navy-950 text-ink">
      <LandingNavbar />
      <main>
        <HeroSection />
        <IncidentWorkflowAnimation />

        <section id="features" className="w-full px-6 py-16 lg:px-12">
          <div className="mb-10 max-w-2xl">
            <p className="text-xs font-semibold tracking-wider text-cyan">CAPABILITIES</p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
              Autonomous investigation with human-grade safety
            </h2>
            <p className="mt-2 text-sm text-mute">
              Every layer of IncidentPilot AI is engineered to reduce MTTR while keeping engineers firmly in control.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <FeatureCard key={f.title} icon={f.icon} title={f.title} description={f.description} accent={f.accent} />
            ))}
          </div>
        </section>

        <ProductPreview />
        <SecuritySection />
      </main>
      <LandingFooter />
    </div>
  );
}
