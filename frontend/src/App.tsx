import { CacheProvider } from "@emotion/react";
import { CssBaseline, ThemeProvider } from "@mui/material";
import { BrowserRouter, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthProvider";
import { RequireAuth, RequireRole, RequireSession } from "./auth/guards";
import { AppShell } from "./components/AppShell";
import { landingPath } from "./lib/access";
import { ChangePasswordPage } from "./pages/ChangePasswordPage";
import { DashboardPage } from "./pages/dashboard/DashboardPage";
import { EquipmentDetailPage } from "./pages/EquipmentDetailPage";
import { EquipmentPage } from "./pages/EquipmentPage";
import { GroupsPage } from "./pages/GroupsPage";
import { ImportPage } from "./pages/ImportPage";
import { LoginPage } from "./pages/LoginPage";
import { PersonnelImportPage } from "./pages/personnel/PersonnelImportPage";
import { PersonnelImportHistoryPage } from "./pages/personnel/PersonnelImportHistoryPage";
import { ReportCreatePage } from "./pages/report/ReportCreatePage";
import { ReportDetailPage } from "./pages/reports/ReportDetailPage";
import { ReportsListPage } from "./pages/reports/ReportsListPage";
import { ReportTypesPage } from "./pages/ReportTypesPage";
import { TagListsPage } from "./pages/TagListsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { EpisodeDetailPage } from "./pages/episodes/EpisodeDetailPage";
import { StoppedEquipmentPage } from "./pages/episodes/StoppedEquipmentPage";
import { UsersPage } from "./pages/UsersPage";
import { rtlCache } from "./theme/rtl";
import { theme } from "./theme/theme";

function Home() {
  const { user } = useAuth();
  return <Navigate to={landingPath(user)} replace />;
}

/** The old history address (`/reports?equipment_id=`) now is the equipment page; bookmarks keep working. */
function Reports() {
  const id = Number(useSearchParams()[0].get("equipment_id"));
  return id ? <Navigate to={`/equipment/${id}`} replace /> : <ReportsListPage />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/change-password" element={<RequireSession><ChangePasswordPage /></RequireSession>} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<Home />} />
        <Route path="/dashboard" element={<RequireRole check="dashboard"><DashboardPage /></RequireRole>} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/:id" element={<ReportDetailPage />} />
        <Route path="/stopped" element={<StoppedEquipmentPage />} />
        <Route path="/episodes/:id" element={<EpisodeDetailPage />} />
        <Route path="/users" element={<RequireRole check="admin-view"><UsersPage /></RequireRole>} />
        <Route path="/groups" element={<GroupsPage />} />
        <Route path="/equipment" element={<EquipmentPage />} />
        <Route path="/equipment/:id" element={<EquipmentDetailPage />} />
        <Route path="/equipment/import" element={<RequireRole check="management"><ImportPage /></RequireRole>} />
        <Route path="/personnel/import" element={<RequireRole check="management"><PersonnelImportPage /></RequireRole>} />
        <Route path="/personnel/import/history" element={<RequireRole check="management"><PersonnelImportHistoryPage /></RequireRole>} />
        <Route path="/reports/new" element={<RequireRole check="reporter"><ReportCreatePage /></RequireRole>} />
        <Route path="/report-types" element={<RequireRole check="management"><ReportTypesPage /></RequireRole>} />
        <Route path="/lists" element={<RequireRole check="lists"><TagListsPage /></RequireRole>} />
        <Route path="/settings" element={<RequireRole check="management"><SettingsPage /></RequireRole>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <CacheProvider value={rtlCache}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <BrowserRouter>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </BrowserRouter>
      </ThemeProvider>
    </CacheProvider>
  );
}
