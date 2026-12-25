"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { AudioLines, BrainCircuit, Check, CircleSlash2, ClipboardCheck, Clock3, Hand, Inbox, Minus, NotebookPen, Pause, PhoneCall, Radio, ScanText, ShieldCheck, Thermometer, TriangleAlert, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import { clock, cn, sourceLabel, took, words } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { LiveEvent, Run, Step, StepStatus } from "@/lib/types";
import { Avatar, Button, ButtonLink, Empty, ErrorNote, Skeleton, TemperatureBadge } from "../ui";

export const STEP_LABEL: Record<StepStatus, string> = {
  pending: "Pending", running: "Running", completed: "Completed", waiting: "Waiting", waiting_config: "Needs setup",
  waiting_approval: "Needs approval", failed: "Failed", skipped: "Skipped",
};
const INK: Record<StepStatus, string> = {
  pending: "text-mute", running: "text-accent", completed: "text-mute", waiting: "text-warn", waiting_config: "text-warn",
  waiting_approval: "text-warn", failed: "text-bad", skipped: "text-mute",
};
const ICON: Record<string, LucideIcon> = {
  received: Inbox, intake: ClipboardCheck, extract: ScanText, analyse: BrainCircuit, classify: Thermometer, brief: NotebookPen, eligibility: ShieldCheck, call: PhoneCall, result: AudioLines, handover: Hand,
};

function Marker({ status, name }: { status: StepStatus; name: string }) {
  const Icon = ICON[name] ?? Check;
  const base = "relative z-10 grid size-6 shrink-0 place-items-center rounded-full transition-colors duration-300";
  if (status === "completed") return <motion.span key="done" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className={cn(base, "bg-ink text-white")}><Check size={12} strokeWidth={3} /></motion.span>;
  if (status === "running") return <span className={cn(base, "animate-[breathe_1.6s_ease-in-out_infinite] bg-accent text-white")}><Icon size={12} strokeWidth={2.2} /></span>;
  if (status === "failed") return <span className={cn(base, "bg-bad text-white")}><X size={12} strokeWidth={3} /></span>;
  if (status.startsWith("waiting")) return <span className={cn(base, "bg-warm text-ink")}><Clock3 size={13} strokeWidth={2.4} /></span>;
  return <span className={cn(base, "border border-line-strong bg-surface text-mute", status === "skipped" && "border-line bg-hover")}>{status === "skipped" ? <Minus size={11} /> : <Icon size={11} />}</span>;
}

export function Track({ steps }: { steps: Step[] }) {
  return (
    <ol aria-label="Workflow steps">
      {steps.map((s, i) => {
        const time = took(s.started_at, s.finished_at);
        const quiet = s.status === "pending" || s.status === "skipped";
        const failed = s.checks?.filter((c) => !c.ok) ?? [];
        return (
          <li key={s.key} data-step={s.key} data-status={s.status} className="relative flex gap-3 pb-3.5 last:pb-0">
            {i < steps.length - 1 && (
              <span aria-hidden className="absolute bottom-0 left-[11.5px] top-6 w-px overflow-hidden bg-line">
                {s.status === "completed" && <motion.span initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ duration: 0.3 }} className="absolute inset-0 origin-top bg-ink/30" />}
                {s.status === "running" && <span className="absolute inset-x-0 top-0 h-1/3 animate-[sweep_1.1s_linear_infinite] bg-accent" />}
              </span>
            )}
            <Marker status={s.status} name={s.key} />
            <div className={"min-w-0 flex-1 pt-0.5"}>
              <div className="flex items-baseline justify-between gap-3">
                <span className={cn("truncate", quiet ? "text-mute" : "font-medium text-fg")}>{s.label}</span>
                <span className={cn("shrink-0 text-[12.5px] tabular-nums", INK[s.status])}>{s.status === "completed" && time ? time : STEP_LABEL[s.status]}</span>
              </div>
              {!quiet && s.detail && <p className="text-[13px] leading-snug text-mute">{s.detail}</p>}
              {s.key === "eligibility" && !!s.checks?.length && (
                <details className="mt-1.5 text-[13px]" open={failed.length > 0}>
                  <summary className="text-mute hover:text-fg">{s.checks.length - failed.length} of {s.checks.length} checks passed</summary>
                  <ul className="mt-1.5 space-y-1">
                    {s.checks.map((c) => (
                      <li key={c.label} className="flex items-start gap-2"><span className={cn("mt-1", c.ok ? "text-ok" : "text-warn")}>{c.ok ? <Check size={13} strokeWidth={3} aria-label="Passed" /> : <TriangleAlert size={13} aria-label="Not passed" />}</span><span className="text-soft">{c.label}<span className="text-mute">: {c.detail}</span></span></li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const DOT: Record<string, string> = { completed: "bg-mute", running: "bg-accent", failed: "bg-bad", skipped: "bg-mute", waiting: "bg-warm", waiting_config: "bg-warm", waiting_approval: "bg-warm" };

export function Feed({ events, className, showLead }: { events: LiveEvent[]; className?: string; showLead?: (id: string) => string | undefined }) {
  return (
    <ol className={cn("space-y-2", className)} aria-label="Event feed">
      <AnimatePresence initial={false}>
        {events.map((e) => {
          const lead = e.lead_id && showLead?.(e.lead_id);
          return (
            <motion.li key={e.id} data-event={e.type} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.18 }} className="flex items-baseline gap-3">
              <time dateTime={e.created_at} className="shrink-0 font-mono text-[12px] text-mute">{clock(e.created_at)}</time>
              <span aria-label={words(e.status)} role="img" className={cn("size-1.5 shrink-0 -translate-y-0.5 rounded-full", DOT[e.status] ?? "bg-mute")} />
              <span className="min-w-0 flex-1 break-words text-[13px] text-soft">{e.message}</span>
              {lead && <Link href={`/leads/${e.lead_id}`} className="shrink-0 font-mono text-[12px] text-mute hover:text-fg">{lead}</Link>}
            </motion.li>
          );
        })}
      </AnimatePresence>
    </ol>
  );
}

export function headline(run: Run): { text: string; tone: string } {
  if (run.paused) return { text: "Paused", tone: "text-warn" };
  if (run.error && run.state === "FAILED") return { text: run.error, tone: "text-bad" };
  if (run.wait_reason) return { text: run.wait_reason, tone: "text-warn" };
  const end: Record<string, string> = { HUMAN_REVIEW: "Sent to your team for review", HUMAN_HANDOVER: "Handed to your team", FOLLOW_UP_REQUIRED: "Follow-up scheduled", CLOSED: "Closed", CANCELLED: "Cancelled" };
  if (end[run.state]) return { text: end[run.state], tone: "text-soft" };
  const step = run.steps.find((s) => s.status === "running") ?? run.steps.find((s) => s.status === "pending");
  return { text: step?.label ?? words(run.state), tone: "text-accent" };
}

export function Progress({ steps }: { steps: Step[] }) {
  const color = (s: StepStatus) => s === "completed" ? "bg-ink" : s === "running" ? "bg-accent" : s === "failed" ? "bg-bad" : s.startsWith("waiting") ? "bg-warm" : "bg-line";
  return <div aria-hidden className="mt-2.5 flex gap-1">{steps.map((s) => <span key={s.key} className={cn("h-1.5 flex-1 rounded-full transition-colors duration-500", color(s.status))} />)}</div>;
}

export function RunControls({ run }: { run: Run }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const act = useMutation({ mutationFn: (action: string) => api(`/runs/${run.id}/${action}`, { method: "POST" }), onSettled: () => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" }) });
  if (!can("agent")) return null;
  const done = !!run.finished_at;
  const button = (action: string, label: string, variant: "primary" | "secondary" | "ghost" = "ghost") => <Button variant={variant} disabled={act.isPending} busy={act.isPending && act.variables === action} onClick={() => act.mutate(action)}>{label}</Button>;
  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        {run.state === "WAITING_FOR_CONFIGURATION" && <ButtonLink href="/integrations" variant="primary">Set up</ButtonLink>}
        {run.state === "WAITING_FOR_APPROVAL" && button("approve", "Approve call", "primary")}
        {run.state === "FAILED" && button("retry", "Retry", "secondary")}
        {!done && (run.paused ? button("resume", "Resume", "secondary") : button("pause", "Pause"))}
        {!done && button("cancel", "Cancel")}
      </div>
      <ErrorNote error={act.error} className="mt-2 w-full" />
    </>
  );
}

export function Operations({ selected, onSelect }: { selected: string | null; onSelect: (id: string) => void }) {
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api<{ items: Run[] }>("/runs?limit=8") });
  const list = runs.data?.items ?? [];
  const id = selected ?? list[0]?.id ?? null;
  const detail = useQuery({ queryKey: ["run", id], enabled: !!id, queryFn: () => api<Run>(`/runs/${id}`) });
  const run = detail.data;
  const feed = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const count = run?.events?.length ?? 0;
  const current = run?.steps.findLast((s) => s.status !== "pending" && s.status !== "skipped")?.key;
  useEffect(() => {
    // Keep the step that is happening in view when the list is taller than its panel.
    const box = track.current, step = box?.querySelector<HTMLElement>(`[data-step="${current}"]`);
    if (box && step) box.scrollTo({ top: step.offsetTop + step.offsetHeight + 60 - box.clientHeight, behavior: "smooth" });
  }, [current, count, id]);
  useEffect(() => { feed.current?.scrollTo({ top: feed.current.scrollHeight, behavior: "smooth" }); }, [count, id]);

  return (
    <section aria-labelledby="ops-title" className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-card xl:min-h-0">
      <header className="flex min-h-11 items-center justify-between gap-3 border-b border-line px-4">
        <h2 id="ops-title" className="heading flex items-center gap-2 text-[14px]">Live AI operations</h2>
        <Link href="/activity" className="text-[13px] text-mute hover:text-fg">All activity</Link>
      </header>
      {runs.error && !runs.data ? <ErrorNote error={runs.error} retry={() => runs.refetch()} className="m-4" />
        : !runs.data ? <Skeleton rows={8} />
        : !id ? <Empty icon={Radio} title="Watching both sources">Submit an enquiry or receive an email. Each step appears here as the backend completes it.</Empty>
        : (
          <>
            {list.length > 1 && (
              <div role="group" aria-label="Recent workflows" className="flex gap-1 overflow-x-auto border-b border-line px-3 py-2">
                {list.map((r) => (
                  <button key={r.id} type="button" aria-pressed={r.id === id} onClick={() => onSelect(r.id)}
                    className={cn("flex shrink-0 items-center gap-1.5 rounded-[6px] px-2 py-1 font-mono text-[12px] text-mute hover:text-fg", r.id === id && "bg-hover text-fg")}>
                    <span aria-hidden className={cn("size-1.5 rounded-full", r.state === "FAILED" ? "bg-hot" : r.finished_at ? "bg-ok" : r.wait_reason || r.paused ? "bg-warm" : "bg-accent")} />
                    {r.lead ?? (r.source === "email" ? "Email" : "New")}
                  </button>
                ))}
              </div>
            )}
            {!run ? detail.error ? <ErrorNote error={detail.error} className="m-4" /> : <Skeleton rows={8} /> : (
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="px-4 pb-3 pt-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="heading flex min-w-0 items-center gap-2.5 text-[16px]">
                      <Avatar name={run.lead_name ?? run.title} className="font-sans" />
                      <span className="truncate">{run.lead_id ? <Link href={`/leads/${run.lead_id}`} className="hover:underline">{run.lead_name ?? run.lead}</Link> : run.title}</span>
                      </p>
                    {run.temperature && <TemperatureBadge value={run.temperature} />}
                  </div>
                  <div className="mt-2 flex items-center justify-between gap-3"><p role="status" className={cn("flex items-center gap-1.5 font-medium", headline(run).tone)}>{run.paused && <Pause size={13} />}{run.state === "CANCELLED" && <CircleSlash2 size={13} />}{headline(run).text}</p><span className="shrink-0 text-[12.5px] font-normal text-mute">{sourceLabel(run.source)}{run.lead && <span className="font-mono text-[12px]"> {run.lead}</span>}</span></div>
                  <Progress steps={run.steps} />
                  <div className="mt-3 empty:hidden"><RunControls run={run} /></div>
                </div>
                <div ref={track} className="relative px-4 pb-4 xl:min-h-0 xl:flex-1 xl:overflow-y-auto"><Track steps={run.steps} /></div>
                <div ref={feed} aria-live="polite" className="max-h-56 min-h-32 flex-1 overflow-y-auto border-t border-line bg-raised px-4 py-3 xl:h-40 xl:flex-none"><Feed events={run.events ?? []} /></div>
              </div>
            )}
          </>
        )}
    </section>
  );
}
