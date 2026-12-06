import { Route, Routes } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import Incidents from "./pages/Incidents";
import Infrastructure from "./pages/Infrastructure";
import Investigation from "./pages/Investigation";
import NotFound from "./pages/NotFound";
import Olostep from "./pages/Olostep";
import Overview from "./pages/Overview";
import Remediation from "./pages/Remediation";
import SettingsPage from "./pages/Settings";
import Verification from "./pages/Verification";
import CyberwaveOverview from "./pages/physical/CyberwaveOverview";
import InspectionHistory from "./pages/physical/InspectionHistory";
import PhysicalInfrastructure from "./pages/physical/PhysicalInfrastructure";
import PhysicalInvestigation from "./pages/physical/PhysicalInvestigation";
import RobotInspection from "./pages/physical/RobotInspection";

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Overview />} />
        <Route path="infrastructure" element={<Infrastructure />} />
        <Route path="incidents" element={<Incidents />} />
        <Route path="investigation" element={<Investigation />} />
        <Route path="investigation/:id" element={<Investigation />} />
        <Route path="olostep" element={<Olostep />} />
        <Route path="remediation" element={<Remediation />} />
        <Route path="verification" element={<Verification />} />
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
