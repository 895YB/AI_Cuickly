import { QueryClient, QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { useContext } from "react";
import { Outlet } from "react-router";

/** One client for the whole session, created when the first data-driven route loads.
 *  Kept out of the homepage bundle: the marketing page fetches nothing. A client provided
 *  higher up (tests) takes precedence. */
const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } },
});

export function QueryRoot() {
  const parent = useContext(QueryClientContext);
  if (parent) return <Outlet />;
  return (
    <QueryClientProvider client={client}>
      <Outlet />
    </QueryClientProvider>
  );
}
