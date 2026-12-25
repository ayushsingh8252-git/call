"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { ago, cn, words } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Lead } from "@/lib/types";
import { Avatar, ErrorNote, Skeleton, TemperatureBadge } from "./ui";

const COLUMNS: [string, string][] = [["new", "bg-line-strong"], ["qualified", "bg-mute/60"], ["contacted", "bg-mute"], ["human_follow_up", "bg-ink"], ["won", "bg-ok"], ["lost", "bg-line-strong"], ["closed", "bg-line-strong"]];
type Data = { items: Lead[]; total: number };

/** Leads by stage. Drag a card, or use the menu on it, to move it. */
export function LeadBoard({ query, onPeek }: { query: string; onPeek: (id: string) => void }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const key = ["leads", "board", query];
  const { data, error, refetch } = useQuery({ queryKey: key, queryFn: () => api<Data>(`/leads?${query}&limit=100`) });
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const move = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => api(`/leads/${id}`, { method: "PATCH", body: { status } }),
    onMutate: async ({ id, status }) => {
      await qc.cancelQueries({ queryKey: key });
      const before = qc.getQueryData<Data>(key);
      if (before) qc.setQueryData<Data>(key, { ...before, items: before.items.map((l) => (l.id === id ? { ...l, status } : l)) });
      return { before };
    },
    onError: (_e, _v, ctx) => qc.setQueryData(key, ctx?.before),
    onSettled: () => qc.invalidateQueries({ queryKey: ["leads"] }),
  });
  if (!data) return error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={8} />;

  return (
    <>
      <ErrorNote error={move.error} className="mb-3" />
      <div className="-mx-4 flex snap-x scroll-px-4 gap-3 overflow-x-auto px-4 pb-4 sm:-mx-8 sm:scroll-px-8 sm:px-8">
        {COLUMNS.map(([status, dot]) => {
          const cards = data.items.filter((l) => l.status === status);
          return (
            <section key={status} aria-label={words(status)}
              onDragOver={(e) => { if (e.dataTransfer.types.includes("text/plain")) { e.preventDefault(); if (over !== status) setOver(status); } }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null); }}
              onDrop={(e) => { e.preventDefault(); const dropped = e.dataTransfer.getData("text/plain"); const lead = data.items.find((l) => l.id === dropped); if (lead && lead.status !== status) move.mutate({ id: lead.id, status }); setDragging(null); setOver(null); }}
              className={cn("flex min-h-[420px] w-[272px] shrink-0 snap-start flex-col rounded-lg bg-raised p-2 ring-1 ring-line transition-shadow", over === status && "ring-2 ring-ink")}>
              <h2 className="flex items-center gap-2 px-2 pb-2.5 pt-1.5 text-[13px] font-medium"><span aria-hidden className={cn("size-2 rounded-full", dot)} />{words(status)}<span className="ml-auto font-normal text-mute">{cards.length}</span></h2>
              <ul className="flex flex-1 flex-col gap-2">
                {cards.map((l) => (
                  <motion.li key={l.id} layout layoutId={l.id} transition={{ type: "spring", stiffness: 500, damping: 40 }}>
                    <div draggable={can("agent")} onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", l.id); setTimeout(() => setDragging(l.id)); /* Chrome cancels a drag whose element changes during dragstart */ }} onDragEnd={() => { setDragging(null); setOver(null); }}
                      className={cn("relative rounded-md border border-line bg-surface p-3 transition-colors hover:border-line-strong", can("agent") && "cursor-grab active:cursor-grabbing", dragging === l.id && "opacity-40")}>
                      <div className="flex items-start gap-2.5"><Avatar name={l.name ?? l.email ?? "?"} className="size-6 text-[10px]" /><div className="min-w-0 flex-1"><Link href={`/leads/${l.id}`} draggable={false} onClick={(e) => { if (!e.ctrlKey && !e.metaKey && !e.shiftKey) { e.preventDefault(); onPeek(l.id); } }} className="block truncate font-medium hover:underline">{l.name ?? l.email ?? l.public_id}</Link><p className="truncate text-[13px] text-mute">{l.service ?? "No service given"}</p></div></div>
                      {l.budget && <p className="mt-2.5 text-[13.5px]">{l.budget}{l.location ? `, ${l.location}` : ""}</p>}
                      <div className="mt-3 flex items-center justify-between gap-2"><TemperatureBadge value={l.temperature} /><span className="text-[12.5px] text-mute">{ago(l.created_at)}</span></div>
                      {can("agent") && <select aria-label={`Move ${l.name ?? l.public_id}`} value={l.status} onChange={(e) => move.mutate({ id: l.id, status: e.target.value })} className="control mt-2.5 py-1 text-[13px]">{COLUMNS.map(([s]) => <option key={s} value={s}>{words(s)}</option>)}</select>}
                    </div>
                  </motion.li>
                ))}
                {cards.length === 0 && <li className="grid flex-1 place-items-center rounded-md p-4 text-center text-[13px] text-mute">{dragging ? "Drop here" : ""}</li>}
              </ul>
            </section>
          );
        })}
      </div>
      {data.total > data.items.length && <p className="text-[13px] text-mute">Showing the newest {data.items.length} of {data.total}. Search or filter to see others.</p>}
    </>
  );
}
