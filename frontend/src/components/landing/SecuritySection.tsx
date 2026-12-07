import { EyeOff, FileCheck2, KeyRound, Lock, ScrollText, ShieldCheck, UserCheck } from "lucide-react";

const SECURITY_ITEMS = [
  { icon: Lock, title: "Organization-Level Isolation", desc: "Strict tenant scoping ensures metrics, logs, incidents, and credentials never cross organization boundaries." },
  { icon: KeyRound, title: "One-Time Agent Enrollment", desc: "Agents enroll using short-lived, single-use tokens exchanged for scoped access credentials." },
  { icon: ShieldCheck, title: "Short-Lived Agent Auth", desc: "Bearer JWTs rotate automatically and can be revoked instantly from the workspace." },
  { icon: UserCheck, title: "Human-Approved Remediation", desc: "Arbitrary AI shell commands are never executed; mutating actions require explicit human approval." },
  { icon: ScrollText, title: "Immutable Audit Logging", desc: "Every login, token rotation, investigation step, approval, and execution is recorded." },
  { icon: EyeOff, title: "Automatic Secret Redaction", desc: "Bearer tokens, API keys, and passwords are redacted before log ingestion or LLM calls." },
  { icon: FileCheck2, title: "Controlled Integrations", desc: "Public health URLs are SSRF-validated against private, loopback, and metadata IP ranges." },
];

export default function SecuritySection() {
  return (
    <section id="security" className="w-full px-6 py-16 lg:px-12">
      <div className="mb-10 max-w-2xl">
        <p className="text-xs font-semibold tracking-wider text-ok">SECURITY BY DESIGN</p>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
          Built for operational safety and strict tenant boundaries
        </h2>
        <p className="mt-2 text-sm text-mute">
          Every autonomous investigation is read-only by default, every secret stays off the browser, and every infrastructure change waits for a human.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {SECURITY_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.title} className="rounded-xl border border-rule bg-navy-800/70 p-4">
              <div className="flex items-center gap-2.5">
                <Icon size={17} className="text-ok" aria-hidden />
                <h3 className="text-sm font-semibold text-ink">{item.title}</h3>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-mute">{item.desc}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}
