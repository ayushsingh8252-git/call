"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { clock } from "@/lib/format";
import { useLive } from "@/lib/live";
import type { Health, Status } from "@/lib/types";
import { Tag, type Tone } from "../ui";

const TONES: Record<Health["state"], Tone> = { ok: "ok", setup: "warn", down: "bad", busy: "accent" };

export function StatusBar() {
  const { connection } = useLive();
  const { data, isError } = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status"), refetchInterval: 15_000 });
  const item = (name: string, h?: Health) => (
    <Link href="/integrations" className="flex min-w-0 items-center gap-2 rounded px-1 hover:text-fg">
      <span className="text-mute">{name}</span>
      {h ? <Tag tone={TONES[h.state]} className="min-w-0 [&]:whitespace-normal">{h.label}</Tag> : <span className="text-mute">…</span>}
    </Link>
  );
  const offline: Health = { state: "down", label: "Unreachable" };
  return (
    <div aria-label="System status" className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line bg-surface min-h-13 px-4 py-2 text-[13px] sm:px-6">
      {item("AI", isError ? offline : data?.ai)}
      {item("Email", isError ? offline : data?.email)}
      {item("Voice", isError ? offline : data?.voice)}
      <span className="flex gap-2 px-1"><span className="text-mute">Active workflows</span><span className="tabular-nums">{data?.active_runs ?? "…"}</span></span>
      <span className="flex gap-2 px-1 sm:ml-auto"><span className="text-mute">Last event</span><span className="font-mono text-[12px]">{data?.last_event_at ? clock(data.last_event_at) : "None yet"}</span></span>
      {connection === "reconnecting" && <span role="status" className="text-warn">Live updates paused. Reconnecting…</span>}
    </div>
  );
}
