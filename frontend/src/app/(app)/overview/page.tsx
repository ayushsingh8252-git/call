"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { FirstSteps, RightNow } from "@/components/dashboard/now";
import { isLate, Queue, useTasks, type Task } from "@/components/dashboard/queue";
import { Results, type Range } from "@/components/dashboard/results";
import { LeadPeek } from "@/components/lead-peek";
import { Avatar, ButtonLink, ErrorNote, Page, Panel, TemperatureBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, sourceLabel } from "@/lib/format";
import { usePeek } from "@/lib/peek";
import type { Overview } from "@/lib/types";

const RANGE = "pickup.range";
const plural = (n: number, one: string, many: string) => (n === 1 ? one : `${n} ${many}`);

/** The page in one sentence, so a glance is enough. */
function summary(now: Task[]): [string, string] {
  if (!now.length) return ["You are all caught up", "Pickup will bring you the next customer who wants a person."];
  const people = new Set(now.map((t) => t.lead_id)).size;
  const hot = new Set(now.filter((t) => t.temperature === "HOT").map((t) => t.lead_id)).size, late = now.filter(isLate).length;
  const notes = [hot && `${plural(hot, "One is", "are")} hot`, late && `${plural(late, hot ? "one is" : "One is", "are")} overdue`].filter(Boolean);
  return [people === 1 ? `${now[0].name} is waiting for you` : `${people} customers are waiting for you`, notes.length ? `${notes.join(", ")}.` : people === 1 ? "Here is what to do next." : "Start with the one at the top."];
}

/** The shape of the page, so nothing jumps when the content arrives. */
function Loading() {
  const block = "animate-pulse rounded-lg bg-raised";
  return (
    <div role="status" aria-label="Loading">
      <div className="mb-5 mt-1 space-y-2.5"><div className="h-8 w-80 max-w-full animate-pulse rounded-md bg-hover" /><div className="h-4 w-56 animate-pulse rounded-full bg-raised" /></div>
      <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]"><div className={`${block} h-96`} /><div className="grid gap-4"><div className={`${block} h-52`} /><div className={`${block} h-40`} /></div></div>
      <div className={`${block} mt-8 h-32`} />
    </div>
  );
}

function Dashboard() {
  const [range, setRange] = useState<Range>("7");
  useEffect(() => { const v = localStorage.getItem(RANGE); if (v === "1" || v === "30") setRange(v); }, []);
  const [lead, peek] = usePeek();
  const tasks = useTasks();
  const { data, error, refetch, isPlaceholderData } = useQuery({ queryKey: ["overview", range], placeholderData: keepPreviousData, queryFn: () => api<Overview>(`/overview?days=${range}`) });
  const problem = !data ? error : !tasks.now ? tasks.error : null;
  if (!data || !tasks.now) return problem ? <ErrorNote error={problem} retry={() => { void refetch(); tasks.retry(); }} /> : <Loading />;
  const fresh = data.enquiries_ever === 0;
  const [title, note] = fresh ? ["Get your first lead in", "Four steps. Each one works without the next."] : summary(tasks.now);
  const seen = [...new Set([...tasks.now.map((t) => t.lead_id), ...data.recent_leads.map((l) => l.id)])];

  return (
    <>
      <div className="mb-5 mt-1"><h2 className="text-[clamp(22px,2.4vw,28px)] font-medium leading-tight tracking-[-0.03em]">{title}</h2><p className="mt-1 text-[14.5px] text-mute">{note}</p></div>
      <div className="grid items-start gap-4 lg:grid-cols-[1.6fr_1fr]">
        {fresh ? <FirstSteps /> : <Queue now={tasks.now} later={tasks.later} peek={peek} />}
        <div className="grid min-w-0 gap-4">
          <RightNow running={tasks.running} lastEnquiry={data.last_enquiry_at} peek={peek} />
          {!fresh && <Panel title="Newest leads" action={<Link href="/leads" className="text-[13px] text-mute hover:text-fg">See all</Link>} bodyClass="p-1.5">
            <ul>{data.recent_leads.slice(0, 5).map((l) => (
              <li key={l.id}><button type="button" onClick={() => peek(l.id)} className="flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left transition-colors hover:bg-hover">
                <Avatar name={l.name ?? l.email ?? "?"} /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{l.name ?? l.email ?? l.public_id}</span><span className="block truncate text-[13px] text-mute">{l.service ?? sourceLabel(l.source)}, {ago(l.created_at)}</span></span><TemperatureBadge value={l.temperature} /></button></li>))}</ul>
            {data.recent_leads.length === 0 && <p className="px-2.5 py-3 text-mute">No leads yet.</p>}
          </Panel>}
        </div>
      </div>
      {!fresh && <Results data={data} range={range} stale={isPlaceholderData} setRange={(r) => { localStorage.setItem(RANGE, r); setRange(r); }} />}
      {data.ai_usage.requests > 0 && <p className="mt-5 text-[13px] text-mute">AI use so far: {data.ai_usage.requests.toLocaleString("en-IN")} requests, {data.ai_usage.tokens.toLocaleString("en-IN")} tokens, about ${data.ai_usage.cost_usd.toFixed(4)} at list price.</p>}
      <LeadPeek id={lead} ids={seen} show={peek} />
    </>
  );
}

export default function OverviewPage() {
  return <Page title="Overview" action={<ButtonLink href="/workspace" variant="primary"><Plus size={14} />New enquiry</ButtonLink>}><Suspense fallback={<Loading />}><Dashboard /></Suspense></Page>;
}
