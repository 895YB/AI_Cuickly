import { Navigate, Outlet, useLocation } from "react-router";
import { ErrorNote, Loading } from "../components/ui.tsx";
import { useSession } from "../lib/sessionContext.ts";

/** Waits for the session check; sends signed-out visitors to /login (unless optional). */
export function RequireSignedIn({ optional = false }: { optional?: boolean }) {
  const session = useSession();
  const location = useLocation();
  if (session.isLoading)
    return (
      <div className="p-8">
        <Loading />
      </div>
    );
  if (session.error)
    return (
      <div className="p-8">
        <ErrorNote error={session.error} />
      </div>
    );
  if (session.isSignedOut && !optional) {
    const returnTo = location.pathname + location.search;
    return <Navigate to={`/login?return_to=${encodeURIComponent(returnTo)}`} replace />;
  }
  return <Outlet />;
}
