import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";
import { ErrorBoundary } from "./components/ErrorBoundary.tsx";
import { Home } from "./pages/Home.tsx";

/** Everything except the homepage is code-split so the marketing page stays small. */

const QueryRoot = lazy(() => import("./lib/QueryRoot.tsx").then((m) => ({ default: m.QueryRoot })));
const SessionProvider = lazy(() =>
  import("./lib/session.tsx").then((m) => ({ default: m.SessionProvider })),
);
const RequireSignedIn = lazy(() =>
  import("./pages/RequireSignedIn.tsx").then((m) => ({ default: m.RequireSignedIn })),
);
const Login = lazy(() => import("./pages/Login.tsx").then((m) => ({ default: m.Login })));
const Onboarding = lazy(() =>
  import("./pages/Onboarding.tsx").then((m) => ({ default: m.Onboarding })),
);
const InviteAccept = lazy(() =>
  import("./pages/InviteAccept.tsx").then((m) => ({ default: m.InviteAccept })),
);
const SystemStatus = lazy(() =>
  import("./pages/SystemStatus.tsx").then((m) => ({ default: m.SystemStatus })),
);
const NotFound = lazy(() => import("./pages/NotFound.tsx").then((m) => ({ default: m.NotFound })));
const Legal = lazy(() => import("./pages/Legal.tsx").then((m) => ({ default: m.Legal })));
const DesignGallery = lazy(() =>
  import("./pages/DesignGallery.tsx").then((m) => ({ default: m.DesignGallery })),
);
const AppLayout = lazy(() =>
  import("./pages/app/AppLayout.tsx").then((m) => ({ default: m.AppLayout })),
);
const AppHome = lazy(() =>
  import("./pages/app/AppLayout.tsx").then((m) => ({ default: m.AppHome })),
);
const Overview = lazy(() =>
  import("./pages/app/Overview.tsx").then((m) => ({ default: m.Overview })),
);
const Optimization = lazy(() =>
  import("./pages/app/optimize/Optimization.tsx").then((m) => ({ default: m.Optimization })),
);
const SettingsLayout = lazy(() =>
  import("./pages/app/Settings.tsx").then((m) => ({ default: m.SettingsLayout })),
);
const OrganizationSettings = lazy(() =>
  import("./pages/app/Settings.tsx").then((m) => ({ default: m.OrganizationSettings })),
);
const AccountSettings = lazy(() =>
  import("./pages/app/Settings.tsx").then((m) => ({ default: m.AccountSettings })),
);
const Members = lazy(() => import("./pages/app/Members.tsx").then((m) => ({ default: m.Members })));
const Directory = lazy(() =>
  import("./pages/app/Directory.tsx").then((m) => ({ default: m.Directory })),
);
const AuditLog = lazy(() =>
  import("./pages/app/AuditLog.tsx").then((m) => ({ default: m.AuditLog })),
);

const Integrations = lazy(() =>
  import("./pages/app/Integrations.tsx").then((m) => ({ default: m.Integrations })),
);
const Visibility = lazy(() =>
  import("./pages/app/Visibility.tsx").then((m) => ({ default: m.Visibility })),
);
const AssetGraph = lazy(() =>
  import("./pages/app/AssetGraph.tsx").then((m) => ({ default: m.AssetGraph })),
);

const Adoption = lazy(() =>
  import("./pages/app/Adoption.tsx").then((m) => ({ default: m.Adoption })),
);
const Cost = lazy(() => import("./pages/app/cost/Cost.tsx").then((m) => ({ default: m.Cost })));

const Roi = lazy(() => import("./pages/app/roi/Roi.tsx").then((m) => ({ default: m.Roi })));
const Control = lazy(() =>
  import("./pages/app/control/Control.tsx").then((m) => ({ default: m.Control })),
);

function Fallback() {
  return <div className="min-h-screen bg-page" aria-busy="true" />;
}

export function App() {
  const { pathname } = useLocation();
  return (
    // Navigating elsewhere clears an error shown for one page (without remounting the app).
    <ErrorBoundary resetKey={pathname}>
      <AppRoutes />
    </ErrorBoundary>
  );
}

function AppRoutes() {
  return (
    <Suspense fallback={<Fallback />}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route element={<QueryRoot />}>
          <Route path="/status" element={<SystemStatus />} />
          <Route path="/design" element={<DesignGallery />} />
          {["privacy", "terms", "security", "dpa"].map((doc) => (
            <Route key={doc} path={`/${doc}`} element={<Legal doc={doc} />} />
          ))}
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
              <Route path="overview" element={<Overview />} />
              <Route path="integrations" element={<Integrations />} />
              <Route path="visibility" element={<Visibility />} />
              <Route path="graph" element={<AssetGraph />} />
              <Route path="adoption" element={<Adoption />} />
              <Route path="cost" element={<Cost />} />
              <Route path="roi" element={<Roi />} />
              <Route path="control" element={<Control />} />
              <Route path="optimization" element={<Optimization />} />
              <Route path="settings" element={<SettingsLayout />}>
                <Route index element={<Navigate to="organization" replace />} />
                <Route path="organization" element={<OrganizationSettings />} />
                <Route path="members" element={<Members />} />
                <Route path="directory" element={<Directory />} />
                <Route path="audit" element={<AuditLog />} />
                <Route path="account" element={<AccountSettings />} />
              </Route>
              {/* Phase 3 paths */}
              <Route path="directory" element={<Navigate to="/app/settings/directory" replace />} />
              <Route path="audit" element={<Navigate to="/app/settings/audit" replace />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
