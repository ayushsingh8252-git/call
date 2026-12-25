"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import type { LiveEvent } from "./types";

export type Connection = "connecting" | "live" | "reconnecting";
type Live = { connection: Connection; events: LiveEvent[] };
const Context = createContext<Live>({ connection: "connecting", events: [] });
export const useLive = () => useContext(Context);

const KEEP = 200;
const SILENCE_MS = 45_000; // the server pings every 20 seconds

export function mergeEvents(current: LiveEvent[], incoming: LiveEvent[]): LiveEvent[] {
  const seen = new Set(current.map((e) => e.id));
  const fresh = incoming.filter((e) => !seen.has(e.id));
  return fresh.length ? [...current, ...fresh].sort((a, b) => a.id - b.id).slice(-KEEP) : current;
}

/** Streams committed backend events. After a drop it resumes from the last id it saw, so nothing is missed. */
export function LiveProvider({ workspaceId, children }: { workspaceId: string; children: ReactNode }) {
  const qc = useQueryClient();
  const [connection, setConnection] = useState<Connection>("connecting");
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const lastId = useRef<number | null>(null);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let closed = false;
    let failures = 0;
    let retry: ReturnType<typeof setTimeout>;
    let silence: ReturnType<typeof setTimeout>;
    let refresh: ReturnType<typeof setTimeout> | undefined;
    let batch: LiveEvent[] = [];
    lastId.current = null;
    setEvents([]);
    setConnection("connecting");

    const refreshQueries = () => {
      // Events say something changed; the API stays the source of truth for what it is now.
      refresh ??= setTimeout(() => {
        refresh = undefined;
        const incoming = batch; // React may run the updater later, after batch has moved on
        batch = [];
        setEvents((cur) => mergeEvents(cur, incoming));
        const setup = incoming.some((e) => e.type.startsWith("integration") || e.type.startsWith("email."));
        void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" || (setup && q.queryKey[1] === "integrations") });
      }, 80);
    };
    const watch = () => {
      clearTimeout(silence);
      silence = setTimeout(() => socket?.close(), SILENCE_MS);
    };
    const again = () => {
      if (closed) return;
      clearTimeout(silence);
      setConnection("reconnecting");
      retry = setTimeout(connect, Math.min(15_000, 500 * 2 ** failures++) * (0.75 + Math.random() / 2));
    };
    async function connect() {
      try {
        const { url, ticket, last_id } = await api<{ url: string; ticket: string; last_id: number }>("/events/ticket");
        if (closed) return;
        if (lastId.current === null) {
          const history = await api<{ items: LiveEvent[] }>("/events?limit=60");
          if (closed) return;
          setEvents((cur) => mergeEvents(cur, history.items));
          lastId.current = Math.min(last_id, history.items[0]?.id ?? last_id);
        }
        socket = new WebSocket(`${url}?ticket=${encodeURIComponent(ticket)}&after=${lastId.current}`);
        socket.onmessage = (m) => {
          watch();
          const data = JSON.parse(m.data);
          if (data.kind === "hello") {
            if (failures) refreshQueries();
            failures = 0;
            setConnection("live");
          } else if (data.kind === "event") {
            lastId.current = data.event.id;
            batch.push(data.event);
            refreshQueries();
          }
        };
        socket.onclose = again;
      } catch {
        again();
      }
    }
    void connect();
    const online = () => { clearTimeout(retry); if (!socket || socket.readyState > 1) { failures = 0; void connect(); } };
    window.addEventListener("online", online);
    return () => {
      closed = true;
      window.removeEventListener("online", online);
      [retry, silence, refresh].forEach(clearTimeout);
      if (socket) { socket.onclose = null; socket.close(); }
    };
  }, [workspaceId, qc]);

  return <Context.Provider value={{ connection, events }}>{children}</Context.Provider>;
}
