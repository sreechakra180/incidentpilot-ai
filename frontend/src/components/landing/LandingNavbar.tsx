import { Menu, ShieldCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../ui";

const NAV_LINKS = [
  { href: "#platform", label: "Platform" },
  { href: "#features", label: "Features" },
  { href: "#security", label: "Security" },
  { href: "#preview", label: "Documentation" },
];

export default function LandingNavbar() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`sticky top-0 z-40 border-b transition-colors ${
        scrolled ? "border-rule bg-navy-950/90 backdrop-blur-md" : "border-transparent bg-navy-950/60 backdrop-blur-sm"
      }`}
    >
      <div className="flex w-full items-center justify-between gap-4 px-6 py-3.5 lg:px-12">
        <Link to="/welcome" className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-lg border border-cyan/30 bg-cyan/10 text-cyan">
            <ShieldCheck size={20} aria-hidden />
          </span>
          <span className="text-lg font-bold tracking-tight text-ink">IncidentPilot <span className="text-cyan">AI</span></span>
        </Link>

        <nav aria-label="Primary" className="hidden items-center gap-6 md:flex">
          {NAV_LINKS.map((l) => (
            <a key={l.href} href={l.href} className="text-sm text-mute transition-colors hover:text-ink">
              {l.label}
            </a>
          ))}
        </nav>

        <div className="hidden items-center gap-2.5 md:flex">
          <Link to="/auth">
            <Button>Sign In</Button>
          </Link>
          <Link to="/auth?mode=register">
            <Button kind="primary">Get Started</Button>
          </Link>
        </div>

        <button
          type="button"
          aria-label={open ? "Close menu" : "Open menu"}
          onClick={() => setOpen((v) => !v)}
          className="rounded-md border border-rule bg-navy-800 p-2 text-ink md:hidden"
        >
          {open ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>

      {open && (
        <div className="border-t border-rule bg-navy-850 px-5 py-4 md:hidden">
          <nav className="flex flex-col gap-3">
            {NAV_LINKS.map((l) => (
              <a
                key={l.href}
                href={l.href}
                onClick={() => setOpen(false)}
                className="text-sm text-mute hover:text-ink"
              >
                {l.label}
              </a>
            ))}
          </nav>
          <div className="mt-4 flex flex-col gap-2">
            <Link to="/auth" onClick={() => setOpen(false)}>
              <Button className="w-full">Sign In</Button>
            </Link>
            <Link to="/auth?mode=register" onClick={() => setOpen(false)}>
              <Button kind="primary" className="w-full">Get Started</Button>
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}
