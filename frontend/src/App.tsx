import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import AppMonitor from "./pages/AppMonitor";
import AuditLogs from "./pages/AuditLogs";
import AuthPage from "./pages/Auth";
import Connections from "./pages/Connections";
import Evaluation from "./pages/Evaluation";
import Incidents from "./pages/Incidents";
import Infrastructure from "./pages/Infrastructure";
import Integrations from "./pages/Integrations";
import Investigation from "./pages/Investigation";
import NotFound from "./pages/NotFound";
import Olostep from "./pages/Olostep";
import Onboarding from "./pages/Onboarding";
import OrgSettings from "./pages/OrgSettings";
import Overview from "./pages/Overview";
import Remediation from "./pages/Remediation";
import Services from "./pages/Services";
import SettingsPage from "./pages/Settings";
import Team from "./pages/Team";
import Verification from "./pages/Verification";
import Welcome from "./pages/Welcome";
import CyberwaveOverview from "./pages/physical/CyberwaveOverview";
import InspectionHistory from "./pages/physical/InspectionHistory";
import PhysicalInfrastructure from "./pages/physical/PhysicalInfrastructure";
import PhysicalInvestigation from "./pages/physical/PhysicalInvestigation";
import RobotInspection from "./pages/physical/RobotInspection";
import { authStorage, get } from "./services/api";

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const loc = useLocation();
  const token = authStorage.getAccess();
  const shouldCheck =
    Boolean(token) &&
    loc.pathname === "/" &&
    localStorage.getItem("incidentpilot.onboarding_done") !== "true";
  const [checking, setChecking] = useState(true);
  const [needsOnboarding, setNeedsOnboarding] = useState(false);

  useEffect(() => {
    if (!shouldCheck) return;
    let active = true;
    get<{ user: { onboarding_completed?: boolean } }>("/auth/me")
      .then((me) => {
        if (!active) return;
        setNeedsOnboarding(me.user?.onboarding_completed === false);
      })
      .catch(() => {
        if (active) setNeedsOnboarding(false);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, [shouldCheck]);

  if (!token) {
    return <Navigate to="/welcome" state={{ from: loc }} replace />;
  }
  if (shouldCheck && checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-navy-950 text-sm text-mute">
        Loading workspace…
      </div>
    );
  }
  if (needsOnboarding && loc.pathname === "/") {
    return <Navigate to="/onboarding" replace />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="welcome" element={<Welcome />} />
      <Route path="auth" element={<AuthPage />} />
      <Route element={<ProtectedRoute><AppLayout /></ProtectedRoute>}>
        <Route index element={<Overview />} />
        <Route path="infrastructure" element={<Infrastructure />} />
        <Route path="services" element={<Services />} />
        <Route path="incidents" element={<Incidents />} />
        <Route path="investigation" element={<Investigation />} />
        <Route path="investigation/:id" element={<Investigation />} />
        <Route path="olostep" element={<Olostep />} />
        <Route path="remediation" element={<Remediation />} />
        <Route path="verification" element={<Verification />} />
        <Route path="connections" element={<Connections />} />
        <Route path="apps/:appId" element={<AppMonitor />} />
        <Route path="evaluation" element={<Evaluation />} />
        <Route path="integrations" element={<Integrations />} />
        <Route path="onboarding" element={<Onboarding />} />
        <Route path="org-settings" element={<OrgSettings />} />
        <Route path="team" element={<Team />} />
        <Route path="audit" element={<AuditLogs />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="physical/cyberwave" element={<CyberwaveOverview />} />
        <Route path="physical/infrastructure" element={<PhysicalInfrastructure />} />
        <Route path="physical/inspection" element={<RobotInspection />} />
        <Route path="physical/investigation" element={<PhysicalInvestigation />} />
        <Route path="physical/history" element={<InspectionHistory />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
