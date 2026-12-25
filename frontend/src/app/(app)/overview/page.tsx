"use client";

import { useQuery } from "@tanstack/react-query";
import { animate, useReducedMotion } from "framer-motion";
import { BrainCircuit, Check, Globe, Inbox, Mail, PhoneCall, Plus, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { DailyChart, TemperatureBar, type Day } from "@/components/charts";
import { Avatar, ButtonLink, Empty, ErrorNote, Page, Panel, Skeleton, TemperatureBadge } from "@/components/ui";
import { Feed } from "@/components/workspace/operations";
import { api } from "@/lib/api";
import { ago, cn, sourceLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Integrations, Lead, LiveEvent } from "@/lib/types";

type Overview = { daily: Day[]; median_seconds_to_qualify: number | null; metrics: Record<string, number>; temperatures: Record<string, number>; ai_usage: { requests: number; tokens: number; cost_usd: number }; recent_leads: Lead[]; recent_events: LiveEvent[] };
const FUNNEL: [string, string, string][] = [["enquiries", "Enquiries", "/leads"], ["qualified", "Hot or warm", "/leads"], ["calls_initiated", "Called", "/calls"], ["calls_connected", "Answered", "/calls"], ["open_handovers", "Waiting for you", "/follow-ups"]];

function Count({ value }: { value: number }) {
  const still = useReducedMotion();
  const [n, setN] = useState(value);
  useEffect(() => {
    if (still) return void setN(value);
    const run = animate(0, value, { duration: 0.7, ease: "easeOut", onUpdate: (v) => setN(Math.round(v)) });
    return () => run.stop();
  }, [value, still]);
  return <>{n.toLocaleString("en-IN")}</>;
}

const speed = (s: number) => (s < 1 ? "under 1 sec" : s < 90 ? `${Math.round(s)} sec` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} hr`);

/** Shown until every part is connected. */
function Setup() {
  const { workspace } = useSession();
  const { data: d } = useQuery({ queryKey: ["static", "integrations"], queryFn: () => api<Integrations>("/integrations") });
  if (!d || workspace.is_demo) return null;
  const parts: [LucideIcon, string, string, boolean][] = [
    [BrainCircuit, "AI", "Reads and ranks each enquiry", d.ai.some((a) => a.configured)], [Mail, "Gmail", "Turns email into leads", d.gmail.connected],
    [Globe, "Website form", "Collects enquiries from your site", d.website.keys.length > 0], [PhoneCall, "Voice", "Calls customers who agreed", d.sarvam.enabled],
  ];
  const done = parts.filter((p) => p[3]).length;
  if (done === parts.length) return null;
  return (
    <section aria-label="Setup" className="mb-4 overflow-hidden rounded-lg border border-line">
      <div className="flex min-h-11 items-center justify-between gap-2 border-b border-line px-4"><h2 className="heading text-[14px]">Finish setting up</h2><p className="text-[13px] tabular-nums text-mute">{done} of {parts.length}</p></div>
      <ul className="grid gap-px bg-line sm:grid-cols-2 xl:grid-cols-4">
        {parts.map(([Icon, name, about, ok]) => (
          <li key={name} className="bg-surface"><Link href="/integrations" className="group flex h-full items-start gap-3 px-4 py-3.5 transition-colors hover:bg-raised">
            <Icon size={16} strokeWidth={1.8} className="mt-0.5 shrink-0 text-mute" aria-hidden />
            <span className="min-w-0 flex-1"><span className="block font-medium">{name}</span><span className="block text-[13px] text-mute">{about}</span></span>
            {ok ? <Check size={15} strokeWidth={2.4} className="mt-0.5 text-ok" aria-label="Connected" /> : <span className="text-[13px] text-mute group-hover:text-fg">Connect</span>}
          </Link></li>))}
      </ul>
    </section>
  );
}

export default function OverviewPage() {
  const { data, error, refetch } = useQuery({ queryKey: ["overview"], queryFn: () => api<Overview>("/overview") });
  const add = <ButtonLink href="/workspace" variant="primary"><Plus size={14} />New enquiry</ButtonLink>;
  if (!data) return <Page title="Overview" action={add}>{error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={8} />}</Page>;
  const m = data.metrics;
  return (
    <Page title="Overview" action={add}>
      <Setup />
      <nav aria-label="Pipeline" className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-5">
        {FUNNEL.map(([key, label, href], i) => (
          <Link key={key} href={href} className={cn("flex flex-col gap-1 bg-surface px-4 py-3.5 transition-colors hover:bg-raised", i === 4 && "max-sm:col-span-2")}>
            <span className="text-[13px] text-mute">{label}</span>
            <span className="text-[26px] font-medium leading-tight tracking-[-0.03em] tabular-nums"><Count value={m[key]} /></span>
          </Link>))}
      </nav>
      <div className="mt-4 grid gap-4 lg:grid-cols-[1.6fr_1fr]">
        <Panel title="Enquiries per day"><DailyChart days={data.daily} /></Panel>
        <Panel title="How ready they are" action={data.median_seconds_to_qualify !== null && <span title="Median time from an enquiry arriving to its verdict" className="text-[13px] text-mute">Ranked in {speed(data.median_seconds_to_qualify)}</span>}><TemperatureBar counts={data.temperatures} /></Panel>
      </div>
      <div className="mt-4 grid items-start gap-4 lg:grid-cols-2">
        <Panel title="Recent leads" action={<Link href="/leads" className="text-[13px] text-mute hover:text-fg">See all</Link>} bodyClass="p-2">
          {data.recent_leads.length === 0 ? <Empty icon={Inbox} title="No leads yet" action={<ButtonLink href="/workspace">Open the lead workspace</ButtonLink>}>Send a test enquiry and watch it move.</Empty> : (
            <ul>{data.recent_leads.map((l) => (
              <li key={l.id}><Link href={`/leads/${l.id}`} className="flex items-center gap-3 rounded-md px-2 py-2 transition-colors hover:bg-hover">
                <Avatar name={l.name ?? l.email ?? "?"} /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{l.name ?? l.email ?? l.public_id}</span><span className="block truncate text-[13px] text-mute">{l.service ?? sourceLabel(l.source)}, {ago(l.created_at)}</span></span><TemperatureBadge value={l.temperature} /></Link></li>))}</ul>)}
        </Panel>
        <Panel title="Recent activity">{data.recent_events.length ? <Feed events={data.recent_events} /> : <p className="text-mute">Nothing has happened yet.</p>}</Panel>
      </div>
      <p className="mt-5 text-[13px] text-mute">AI usage: {data.ai_usage.requests.toLocaleString("en-IN")} requests, {data.ai_usage.tokens.toLocaleString("en-IN")} tokens, about ${data.ai_usage.cost_usd.toFixed(4)} at list price.</p>
    </Page>
  );
}
