import { createContext, useContext } from "react";
import type { Me, Membership } from "./api.ts";

export type SessionValue = {
  me: Me | undefined;
  isLoading: boolean;
  isSignedOut: boolean;
  error: Error | null;
  currentOrg: Membership | undefined;
  selectOrg: (orgId: string) => void;
  signOut: () => Promise<void>;
  refresh: () => Promise<unknown>;
};

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>");
  return value;
}
