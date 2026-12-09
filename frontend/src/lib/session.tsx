import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, type ReactNode } from "react";
import { ApiError, api, getOrgId, setOrgId, type Me } from "./api.ts";
import { SessionContext, type SessionValue } from "./sessionContext.ts";

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/v1/me", { org: false }),
    retry: false,
  });

  const isSignedOut = query.error instanceof ApiError && query.error.status === 401;
  const memberships = query.data?.memberships;
  const stored = getOrgId();
  const currentOrg = memberships?.find((m) => m.org_id === stored) ?? memberships?.[0];

  // Saved synchronously, not in an effect: child pages fire their first requests during the
  // same commit (child effects run before parent effects) and must already send X-Org-Id.
  if (currentOrg && currentOrg.org_id !== stored) setOrgId(currentOrg.org_id);

  const selectOrg = useCallback(
    (orgId: string) => {
      setOrgId(orgId);
      // Everything cached belongs to the previous organization.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      void queryClient.invalidateQueries({ queryKey: ["me"] });
    },
    [queryClient],
  );

  const signOut = useCallback(async () => {
    await api("/api/v1/auth/logout", { method: "POST", org: false });
    setOrgId(null);
    queryClient.clear();
    window.location.assign("/login");
  }, [queryClient]);

  const value = useMemo<SessionValue>(
    () => ({
      me: query.data,
      isLoading: query.isPending,
      isSignedOut,
      error: isSignedOut ? null : query.error,
      currentOrg,
      selectOrg,
      signOut,
      refresh: query.refetch,
    }),
    [
      query.data,
      query.isPending,
      query.error,
      query.refetch,
      isSignedOut,
      currentOrg,
      selectOrg,
      signOut,
    ],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
