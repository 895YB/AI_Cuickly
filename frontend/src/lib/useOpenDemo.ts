import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api } from "./api.ts";
import { useSession } from "./sessionContext.ts";

/** Opens the user's demo workspace, creating it on first use. */
export function useOpenDemo() {
  const session = useSession();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: () => api<{ id: string }>("/api/v1/orgs/demo", { method: "POST", org: false }),
    onSuccess: async (org) => {
      session.selectOrg(org.id);
      await session.refresh();
      navigate("/app/overview");
    },
  });
}
