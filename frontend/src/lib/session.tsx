"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setWorkspace } from "./api";
import type { Me, WorkspaceInfo } from "./types";

type Session = { me: Me; workspace: Me["workspaces"][number]; can: (role: "agent" | "admin") => boolean; switchTo: (id: string) => void };
const Context = createContext<Session | null>(null);
const STORE = "pickup.workspace";
const RANK: Record<string, number> = { viewer: 0, agent: 1, admin: 2, owner: 3 };

export function useSession() {
  const value = useContext(Context);
  if (!value) throw new Error("useSession outside SessionProvider");
  return value;
}

export function SessionProvider({ children, fallback }: { children: ReactNode; fallback: (error: string | null, retry: () => void) => ReactNode }) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState<string | null>(null);
  const me = useQuery({ queryKey: ["static", "me"], queryFn: () => api<Me>("/me") });

  useEffect(() => { setChosen(localStorage.getItem(STORE)); }, []);

  const workspace = me.data?.workspaces.find((w) => w.id === chosen) ?? me.data?.workspaces[0];
  setWorkspace(workspace?.id ?? null);

  const switchTo = useCallback((id: string) => {
    localStorage.setItem(STORE, id);
    setWorkspace(id);
    qc.removeQueries({ predicate: (q) => q.queryKey[1] !== "me" });
    setChosen(id);
  }, [qc]);

  const value = useMemo(() => me.data && workspace ? {
    me: me.data, workspace, switchTo, can: (role: "agent" | "admin") => RANK[workspace.role] >= RANK[role],
  } : null, [me.data, workspace, switchTo]);

  if (!value) return fallback(me.error ? me.error.message : null, () => me.refetch());
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export const useWorkspaceInfo = () => useQuery({ queryKey: ["static", "workspace"], queryFn: () => api<WorkspaceInfo>("/workspace") });
