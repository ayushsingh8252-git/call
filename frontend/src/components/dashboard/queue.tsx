"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronRight, PhoneCall, Undo2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "@/lib/api";
import { cn, due, urgency } from "@/lib/format";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { FollowUp, Handover, LeadDetail, Run, Temperature } from "@/lib/types";
import { Contact } from "../contact";
import { Avatar, Button, ErrorNote, Tabs, TemperatureBadge } from "../ui";

type Kind = "handover" | "follow-up" | "approval";
export type Task = { key: string; kind: Kind; id: string; lead_id: string; name: string; temperature: Temperature | null; todo: string; why: string; due: string | null; owner: string | null; taken: boolean };
type Send = { task: Task; path: string; method?: string; body?: object };

const SHOWN = 6;
const refresh = (key: readonly unknown[]) => key[0] !== "static";

/** Everything only a person can do, most urgent first. */
export function useTasks() {
  const handovers = useQuery({ queryKey: ["handovers", "open"], queryFn: () => api<{ items: Handover[] }>("/handovers?status=active"), refetchInterval: 60_000 });
  const followUps = useQuery({ queryKey: ["follow-ups", "open"], queryFn: () => api<{ items: FollowUp[] }>("/follow-ups?status=open"), refetchInterval: 60_000 });
  const runs = useQuery({ queryKey: ["runs", "active"], queryFn: () => api<{ items: Run[] }>("/runs?active=true&limit=50") });
  const error = handovers.error ?? followUps.error ?? runs.error;
  if (!handovers.data || !followUps.data || !runs.data) return { error, now: null, later: [] as Task[], running: null, retry: () => { void handovers.refetch(); void followUps.refetch(); void runs.refetch(); } };
  const tonight = new Date().setHours(23, 59, 59, 999);
  const person = (name: string | null, lead: string) => name ?? lead;
  const all: Task[] = [
    ...runs.data.items.filter((r) => r.state === "WAITING_FOR_APPROVAL" && r.lead_id).map((r): Task => ({ key: `run-${r.id}`, kind: "approval", id: r.id, lead_id: r.lead_id!, name: person(r.lead_name, r.lead ?? ""), temperature: r.temperature, todo: "Approve the AI call", why: r.wait_reason ?? "The assistant is ready to ring", due: null, owner: null, taken: false })),
    ...handovers.data.items.map((h): Task => ({ key: `handover-${h.id}`, kind: "handover", id: h.id, lead_id: h.lead_id, name: person(h.lead_name, h.lead), temperature: h.context.temperature, todo: h.recommended_action, why: h.reason, due: h.due_at, owner: h.assigned_to, taken: h.status === "accepted" })),
    ...followUps.data.items.map((f): Task => ({ key: `follow-up-${f.id}`, kind: "follow-up", id: f.id, lead_id: f.lead_id, name: person(f.lead_name, f.lead), temperature: f.temperature, todo: f.title, why: f.note || "Scheduled follow-up", due: f.due_at, owner: f.assignee_id, taken: false })),
  ];
  const isLater = (t: Task) => t.kind === "follow-up" && new Date(t.due!).getTime() > tonight;
  const time = (t: Task) => (t.due ? new Date(t.due).getTime() : 0);
  return {
    error: null, retry: () => {}, running: runs.data.items.filter((r) => r.state !== "WAITING_FOR_APPROVAL"),
    now: all.filter((t) => !isLater(t)).sort((a, b) => urgency(a.temperature) - urgency(b.temperature) || time(a) - time(b)),
    later: all.filter(isLater).sort((a, b) => time(a) - time(b)),
  };
}

export const isLate = (t: Task) => !!t.due && new Date(t.due).getTime() < Date.now();

export function Queue({ now, later, peek }: { now: Task[]; later: Task[]; peek: (id: string) => void }) {
  const qc = useQueryClient();
  const { me, can } = useSession();
  const members = useWorkspaceInfo().data?.members ?? [];
  const team = members.length > 1;
  const list = useRef<HTMLUListElement>(null);
  const [picked, setView] = useState<"all" | "mine" | "late">("all");
  const [opened, setOpened] = useState<string | null | undefined>(undefined); // undefined opens the first one
  const [every, setEvery] = useState(false);
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set()); // finished here, before the server has answered
  const [last, setLast] = useState<Task | null>(null);

  const bring = (key: string) => setGone((g) => new Set([...g].filter((k) => k !== key)));
  const send = useMutation({
    scope: { id: "queue" }, // one at a time, so an undo can never overtake what it undoes
    mutationFn: ({ path, method = "PATCH", body }: Send) => api(path, { method, body }),
    onError: (_e, { task }) => { bring(task.key); setLast(null); },
    onSettled: () => qc.invalidateQueries({ predicate: (q) => refresh(q.queryKey) }),
  });
  const known = [...now, ...later].map((t) => t.key).join();
  useEffect(() => { setGone((g) => { const kept = [...g].filter((k) => known.split(",").includes(k)); return kept.length === g.size ? g : new Set(kept); }); }, [known]);
  useEffect(() => { if (!last) return; const t = setTimeout(() => setLast(null), 10_000); return () => clearTimeout(t); }, [last]);

  const mine = (t: Task) => t.owner === me.id;
  const left = now.filter((t) => !gone.has(t.key));
  const late = left.filter(isLate);
  const tabs: [typeof picked, string][] = [["all", "All"]];
  if (team) tabs.push(["mine", `Mine ${left.filter(mine).length}`]);
  if (late.length) tabs.push(["late", `Overdue ${late.length}`]);
  const filterable = left.length > 2 && tabs.length > 1;
  const view = filterable && tabs.some(([k]) => k === picked) ? picked : "all";
  const matching = view === "mine" ? left.filter(mine) : view === "late" ? late : left;
  const rows = every ? matching : matching.slice(0, SHOWN);
  const open = opened === undefined ? rows[0]?.key : opened;

  const finish = (task: Task) => {
    setGone((g) => new Set(g).add(task.key));
    setOpened(undefined);
    setLast(task.kind === "approval" ? null : task);
    send.mutate(task.kind === "approval" ? { task, path: `/runs/${task.id}/approve`, method: "POST" }
      : task.kind === "handover" ? { task, path: `/handovers/${task.id}`, body: { action: "resolve" } }
      : { task, path: `/follow-ups/${task.id}`, body: { status: "done" } });
    setTimeout(() => list.current?.querySelector<HTMLElement>(`[data-row]:not([data-row="${task.key}"])`)?.focus(), 60);
  };
  const undo = (task: Task) => {
    bring(task.key); setOpened(task.key); setLast(null);
    send.mutate({ task, ...(task.kind === "handover" ? { path: `/handovers/${task.id}`, body: { action: "reopen" } } : { path: `/follow-ups/${task.id}`, body: { status: "open" } }) });
  };
  const tomorrow = (task: Task) => {
    const at = new Date(); at.setDate(at.getDate() + 1); at.setHours(10, 0, 0, 0);
    setOpened(undefined);
    send.mutate({ task, path: `/follow-ups/${task.id}`, body: { due_at: at.toISOString() } });
  };
  const move = (e: KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const all = [...(list.current?.querySelectorAll<HTMLElement>("[data-row]") ?? [])];
    const i = all.indexOf(document.activeElement as HTMLElement);
    if (i < 0) return;
    e.preventDefault();
    all[i + (e.key === "ArrowDown" ? 1 : -1)]?.focus();
  };

  return (
    <section aria-labelledby="todo" className="min-w-0 overflow-hidden rounded-lg border border-line bg-surface shadow-card">
      <header className="flex min-h-12 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-line px-4 py-2">
        <h2 id="todo" className="heading text-[14px]">To do now{left.length > 0 && <span className="ml-1.5 font-normal tabular-nums text-mute">{left.length}</span>}</h2>
        {filterable && <Tabs label="Show" value={view} onChange={(v) => { setView(v); setOpened(undefined); }} options={tabs} />}
      </header>
      <ErrorNote error={send.error} className="m-4 mb-0" />
      {matching.length === 0 ? (
        <div className="flex items-start gap-3.5 px-4 py-8"><span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-hover text-ok"><Check size={16} strokeWidth={2.4} /></span><div><p className="font-medium">{view === "all" ? "Nothing needs you" : view === "mine" ? "Nothing is assigned to you" : "Nothing is overdue"}</p><p className="text-mute">{view === "all" ? "When a customer wants a person, they appear here with what to do next." : "See All for everything else."}</p></div></div>
      ) : (
        <ul ref={list} onKeyDown={move} className="divide-y divide-line">
          <AnimatePresence initial={false}>
            {rows.map((t) => {
              const isOpen = t.key === open;
              const claim = team && t.kind === "handover" && !t.owner;
              const act = !can("agent") ? null : claim
                ? <Button variant={isOpen ? "primary" : "secondary"} onClick={() => { setOpened(t.key); send.mutate({ task: t, path: `/handovers/${t.id}`, body: { action: "accept" } }); }}>Take over</Button>
                : <Button variant={isOpen ? "primary" : "secondary"} aria-label={t.kind === "approval" ? `Approve the call to ${t.name}` : `Mark ${t.name} done`} onClick={() => finish(t)}>{t.kind === "approval" ? <><PhoneCall size={14} />Approve</> : <><Check size={14} strokeWidth={2.4} />Done</>}</Button>;
              return (
                <motion.li key={t.key} layout="position" exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }} className="overflow-hidden">
                  <div className={cn("flex items-center gap-3 pr-4 transition-colors", !isOpen && "hover:bg-raised")}>
                    <button type="button" data-row={t.key} aria-expanded={isOpen} onClick={() => setOpened(isOpen ? null : t.key)} onMouseEnter={() => void qc.prefetchQuery({ queryKey: ["lead", t.lead_id], queryFn: () => api(`/leads/${t.lead_id}`), staleTime: 30_000 })}
                      className="flex min-w-0 flex-1 items-center gap-3 py-3 pl-4 text-left -outline-offset-2">
                      <Avatar name={t.name} className="size-9 text-[12px]" />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-2"><span className="truncate font-medium">{t.name}</span>{t.temperature && <TemperatureBadge value={t.temperature} />}</span>
                        <span className={cn("block text-[13.5px] text-soft", !isOpen && "truncate")}>{t.todo}</span>
                      </span>
                      {t.due && <span className={cn("shrink-0 text-[12.5px] tabular-nums", isLate(t) ? "font-medium text-bad" : "text-mute")}>{due(t.due)}</span>}
                      <ChevronRight size={15} aria-hidden className={cn("shrink-0 text-mute transition-transform", isOpen && "rotate-90")} />
                    </button>
                    <span className="max-sm:hidden">{act}</span>
                  </div>
                  <AnimatePresence initial={false}>
                    {isOpen && <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.18 }} className="overflow-hidden">
                      <Detail task={t} team={team} peek={peek} act={act} assign={(id) => send.mutate({ task: t, ...(t.kind === "handover" ? { path: `/handovers/${t.id}`, body: { action: "assign", assignee_id: id } } : { path: `/follow-ups/${t.id}`, body: { assignee_id: id } }) })} tomorrow={() => tomorrow(t)} />
                    </motion.div>}
                  </AnimatePresence>
                </motion.li>
              );
            })}
          </AnimatePresence>
        </ul>
      )}
      {matching.length > SHOWN && <button type="button" onClick={() => setEvery(!every)} className="w-full border-t border-line py-2.5 text-[13px] font-medium text-soft hover:bg-raised hover:text-fg">{every ? "Show fewer" : `Show all ${matching.length}`}</button>}
      <div role="status">{last && <div className="flex items-center justify-between gap-3 border-t border-line bg-raised px-4 py-2"><p className="min-w-0 truncate text-[13px] text-soft">{last.name} is done.</p><Button variant="ghost" onClick={() => undo(last)}><Undo2 size={14} />Undo</Button></div>}</div>
      {later.length > 0 && <Link href="/follow-ups" className="flex items-center justify-between gap-3 border-t border-line px-4 py-3 text-[13px] text-mute transition-colors hover:bg-raised hover:text-fg"><span className="min-w-0 truncate">Later: {later[0].todo}, {later[0].name}{later.length > 1 && `, and ${later.length - 1} more`}</span><span className="shrink-0">{due(later[0].due!)}</span></Link>}
    </section>
  );
}

function Detail({ task: t, team, peek, act, assign, tomorrow }: { task: Task; team: boolean; peek: (id: string) => void; act: React.ReactNode; assign: (id: string | null) => void; tomorrow: () => void }) {
  const { can } = useSession();
  const members = useWorkspaceInfo().data?.members ?? [];
  const { data: l, error } = useQuery({ queryKey: ["lead", t.lead_id], queryFn: () => api<LeadDetail>(`/leads/${t.lead_id}`) });
  const ask = l?.analysis?.missing_information ?? [];
  const said = l?.enquiries[0]?.message;
  return (
    <div className="space-y-3.5 pb-4 pl-4 pr-4 sm:pl-16">
      <p className="text-[13px] text-mute">{t.why}</p>
      {!l ? error ? <ErrorNote error={error} /> : <div role="status" aria-label="Loading" className="space-y-3.5"><div className="h-11 animate-pulse rounded-lg bg-raised" /><div className="h-5 w-52 animate-pulse rounded-full bg-hover" /><div className="h-8 w-72 max-w-full animate-pulse rounded-md bg-hover" /></div> : <>
        {said && <blockquote className="line-clamp-4 whitespace-pre-wrap break-words rounded-lg bg-raised px-3.5 py-2.5 leading-relaxed">{said}</blockquote>}
        {ask.length > 0 && <p className="text-[13.5px] text-soft"><span className="font-medium text-fg">Ask about:</span> {ask.join(", ")}</p>}
        <Contact phone={l.phone} email={l.email} />
      </>}
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <span className="empty:hidden sm:hidden">{act}</span>
        <Button variant="ghost" className="sm:-ml-3" onClick={() => peek(t.lead_id)}>See everything</Button>
        {t.kind === "follow-up" && can("agent") && <Button variant="ghost" onClick={tomorrow}>Move to tomorrow</Button>}
        {team && t.kind !== "approval" && can("agent") && <select aria-label={`Assign ${t.name}`} value={t.owner ?? ""} onChange={(e) => assign(e.target.value || null)} className="control ml-auto w-auto py-1 text-[13px]"><option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>}
      </div>
    </div>
  );
}
