/** Mirrors the server's role → permission map for showing or hiding controls.
 *  The server remains the authority; hidden buttons are a convenience, not security. */
export type UiPermission =
  "org:write" | "members:read" | "members:write" | "directory:write" | "audit:read";

const ROLE_PERMISSIONS: Record<string, UiPermission[]> = {
  owner: ["org:write", "members:read", "members:write", "directory:write", "audit:read"],
  admin: ["org:write", "members:read", "members:write", "directory:write", "audit:read"],
  finance: ["members:read", "audit:read"],
  team_lead: ["members:read"],
  viewer: [],
};

export function can(role: string | undefined, permission: UiPermission): boolean {
  return !!role && (ROLE_PERMISSIONS[role] ?? []).includes(permission);
}
