import type { LucideIcon } from "lucide-react";

interface FeatureCardProps {
  icon: LucideIcon;
  title: string;
  description: string;
  accent?: string;
}

export default function FeatureCard({ icon: Icon, title, description, accent = "text-cyan bg-cyan/10 border-cyan/25" }: FeatureCardProps) {
  return (
    <div className="group rounded-xl border border-rule bg-navy-800/80 p-5 transition-all duration-200 hover:-translate-y-0.5 hover:border-cyan/40 hover:bg-navy-700/60">
      <span className={`inline-flex size-10 items-center justify-center rounded-lg border ${accent}`}>
        <Icon size={19} aria-hidden />
      </span>
      <h3 className="mt-4 text-base font-semibold text-ink">{title}</h3>
      <p className="mt-1.5 text-sm leading-relaxed text-mute">{description}</p>
    </div>
  );
}
