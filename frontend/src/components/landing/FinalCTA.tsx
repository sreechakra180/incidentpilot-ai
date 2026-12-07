import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "../ui";

export default function FinalCTA() {
  return (
    <section className="w-full px-6 py-16 lg:px-12">
      <div className="rounded-2xl border border-cyan/25 bg-gradient-to-br from-navy-800 via-navy-850 to-navy-800 p-8 text-center sm:p-12">
        <h2 className="mx-auto max-w-xl text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
          Make your infrastructure resilient with AI.
        </h2>
        <p className="mx-auto mt-3 max-w-lg text-sm text-mute">
          Connect your applications and let IncidentPilot handle the investigation work.
        </p>
        <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
          <Link to="/auth?mode=register" className="w-full sm:w-auto">
            <Button kind="primary" className="w-full px-6 py-2.5 text-sm sm:w-auto">
              Start Monitoring Free <ArrowRight size={15} />
            </Button>
          </Link>
          <Link to="/auth" className="w-full sm:w-auto">
            <Button className="w-full px-6 py-2.5 text-sm sm:w-auto">Sign In</Button>
          </Link>
        </div>
      </div>
    </section>
  );
}
