import { api } from "./api.ts";

/** How this deployment signs people in (GET /api/v1/auth/config). */
export type AuthConfig = { provider: "workos" | "dev" | "guest"; guest_ttl_hours?: number | null };

export const authConfigQuery = {
  queryKey: ["auth-config"],
  queryFn: () => api<AuthConfig>("/api/v1/auth/config", { org: false }),
};
