"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Check } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { ago, cn } from "@/lib/format";
import type { Integrations, Run, Status } from "@/lib/types";
import { Avatar, ButtonLink, Panel, Tag, type Tone } from "../ui";
import { headline, Progress } from "../workspace/operations";

const useIntegrations = () => useQuery({ queryKey: ["static", "integrations"], queryFn: () => api<Integrations>("/integrations") }).data;
const TONE: Record<string, Tone> = { ok: "ok", setup: "warn", down: "bad", busy: "accent" };

/** What Pickup is doing by itself, and whether each part it needs is working. */
export function RightNow({ running, lastEnquiry, peek }: { running: Run[]; lastEnquiry: string | null; peek: (id: string) => void }) {
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status"), refetchInterval: 15_000 }).data;
  const form = useIntegrations()?.website.keys.length;
  const stuck: Record<string, Run[]> = {};
  for (const r of running) if (r.state === "WAITING_FOR_CONFIGURATION") (stuck[r.wait_reason ?? "Waiting for setup"] ??= []).push(r);
  const moving = running.filter((r) => r.state !== "WAITING_FOR_CONFIGURATION");
  const parts: [string, string, Tone][] = status ? [["AI", status.ai.label, TONE[status.ai.state]], ["Email", status.email.label, TONE[status.email.state]], ...(form === undefined ? [] : [["Website form", form ? "Connected" : "Not connected", form ? "ok" : "warn"] as [string, string, Tone]]), ["Voice calls", status.voice.label, TONE[status.voice.state]]] : [];
  return (
    <Panel title="Pickup right now" bodyClass="p-0" action={<Link href="/activity" className="text-[13px] text-mute hover:text-fg">Activity</Link>}>
      {Object.entries(stuck).map(([reason, r]) => (
        <div key={reason} className="flex items-center justify-between gap-3 border-b border-line px-4 py-3"><p className="min-w-0"><span className="block font-medium">{r.length === 1 ? `${r[0].lead_name ?? r[0].lead ?? "One lead"} is on hold` : `${r.length} leads are on hold`}</span><span className="block text-[13px] text-mute">{reason}</span></p><ButtonLink href="/integrations" variant="secondary">Set up</ButtonLink></div>))}
      {moving.length ? <ul className="border-b border-line py-1">{moving.slice(0, 4).map((r) => { const h = headline(r); const body = <><Avatar name={r.lead_name ?? r.title} /><span className="min-w-0 flex-1"><span className="flex items-baseline justify-between gap-3"><span className="truncate font-medium">{r.lead_name ?? r.lead ?? r.title}</span><span className={cn("truncate text-[13px]", h.tone)}>{h.text}</span></span><Progress steps={r.steps} /></span></>; const row = "flex w-full items-center gap-3 px-4 py-2.5 text-left"; return <li key={r.id}>{r.lead_id ? <button type="button" onClick={() => peek(r.lead_id!)} className={cn(row, "hover:bg-raised")}>{body}</button> : <div className={row}>{body}</div>}</li>; })}</ul>
        : <p className="border-b border-line px-4 py-3.5 text-mute">{lastEnquiry ? `Waiting for the next enquiry. The last one came ${ago(lastEnquiry)}.` : "Waiting for the first enquiry."}</p>}
      <ul className="py-1.5">
        {parts.map(([name, label, tone]) => <li key={name}><Link href="/integrations" className="flex items-center justify-between gap-4 px-4 py-1.5 transition-colors hover:bg-raised"><span className="text-[13.5px] text-soft">{name}</span><Tag tone={tone} className="min-w-0"><span className="truncate">{label}</span></Tag></Link></li>)}
      </ul>
    </Panel>
  );
}

/** Replaces the figures until there is something to count. */
export function FirstSteps() {
  const d = useIntegrations();
  const steps: [string, string, string, boolean][] = [
    ["Connect the AI", "It reads each enquiry and ranks it.", "/integrations", !!d?.ai.some((a) => a.configured)],
    ["Send a test enquiry", "Watch it go from message to lead, step by step.", "/workspace", false],
    ["Connect where customers write", "Your website form, Gmail, or both.", "/integrations", !!d && (d.gmail.connected || d.website.keys.length > 0)],
    ["Turn on calling", "The assistant rings customers who agreed to it.", "/integrations", !!d?.sarvam.enabled],
  ];
  const next = steps.findIndex((s) => !s[3]);
  return (
    <ol aria-label="First steps" className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
      {steps.map(([title, about, href, done], i) => (
        <li key={title} className="border-b border-line last:border-0"><Link href={href} className="group flex items-center gap-4 px-4 py-4 transition-colors hover:bg-raised sm:px-5">
          <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full border text-[13px] font-medium tabular-nums", done ? "border-ink bg-ink text-white" : i === next ? "border-ink" : "border-line-strong text-mute")}>{done ? <Check size={14} strokeWidth={3} /> : i + 1}</span>
          <span className="min-w-0 flex-1"><span className={cn("block font-medium", done && "text-mute")}>{title}{done && <span className="sr-only"> (done)</span>}</span><span className="block text-[13.5px] text-mute">{about}</span></span>
          {!done && <ArrowRight size={16} aria-hidden className="text-mute transition-transform group-hover:translate-x-0.5 group-hover:text-fg" />}
        </Link></li>))}
    </ol>
  );
}
