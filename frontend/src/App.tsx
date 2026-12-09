import { Route, Routes } from "react-router";
import { SessionProvider } from "./lib/session.tsx";
import { AppHome, AppLayout } from "./pages/app/AppLayout.tsx";
import { AuditLog } from "./pages/app/AuditLog.tsx";
import { Directory } from "./pages/app/Directory.tsx";
import { Members } from "./pages/app/Members.tsx";
import { Home } from "./pages/Home.tsx";
import { InviteAccept } from "./pages/InviteAccept.tsx";
import { Login } from "./pages/Login.tsx";
import { NotFound } from "./pages/NotFound.tsx";
import { Onboarding } from "./pages/Onboarding.tsx";
import { RequireSignedIn } from "./pages/RequireSignedIn.tsx";
import { SystemStatus } from "./pages/SystemStatus.tsx";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/status" element={<SystemStatus />} />
      <Route
        element={
          <SessionProvider>
            <RequireSignedIn optional />
          </SessionProvider>
        }
      >
        <Route path="/login" element={<Login />} />
      </Route>
      <Route
        element={
          <SessionProvider>
            <RequireSignedIn />
          </SessionProvider>
        }
      >
        <Route path="/onboarding" element={<Onboarding />} />
        <Route path="/invite/:token" element={<InviteAccept />} />
        <Route path="/app" element={<AppLayout />}>
          <Route index element={<AppHome />} />
          <Route path="settings/members" element={<Members />} />
          <Route path="directory" element={<Directory />} />
          <Route path="audit" element={<AuditLog />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
