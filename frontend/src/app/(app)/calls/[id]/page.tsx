"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Bot } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Avatar, Button, CallTag, ErrorNote, Facts, Panel, Skeleton } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { clock, cn, dateTime, duration, words } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { CallDetail } from "@/lib/types";

function Recording({ id }: { id: string }) {
  const { workspace } = useSession();
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const load = useMutation({ mutationFn: async () => {
    const res = await fetch(`/api/calls/${id}/recording`, { headers: { "X-Workspace-Id": workspace.id } });
    if (!res.ok) throw new ApiError((await res.json().catch(() => null))?.detail ?? "The recording could not be loaded.", res.status);
    setUrl(URL.createObjectURL(await res.blob()));
  } });
  return url ? <audio controls src={url} className="w-full" /> : <><Button busy={load.isPending} onClick={() => load.mutate()}>Load recording</Button><ErrorNote error={load.error} className="mt-3" /></>;
}

export default function CallPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const { data: c, error, refetch } = useQuery({ queryKey: ["call", id], queryFn: () => api<CallDetail>(`/calls/${id}`) });
  if (!c) return <div className="p-6">{error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={8} />}</div>;
  return (
    <div className="mx-auto w-full max-w-[1360px] px-4 py-5 sm:px-6">
      <Link href="/calls" className="inline-flex items-center gap-1 text-[13.5px] text-mute hover:text-fg"><ArrowLeft size={14} />Voice calls</Link>
      <header className="mb-5 mt-4 flex flex-wrap items-center gap-x-4 gap-y-3"><Avatar name={c.lead_name ?? c.lead} className="size-10 text-[14px]" /><div className="min-w-0 flex-1 max-sm:basis-[60%]"><h1 className="heading text-[20px]">Call to {c.lead_name ?? c.lead}</h1><p className="text-[13px] text-mute">{c.initiated_at ? dateTime(c.initiated_at) : "Not started"}</p></div>{c.duration_seconds !== null && <span className="text-[15px] font-medium tabular-nums">{duration(c.duration_seconds)}</span>}<span className="rounded-md border border-line px-2 py-0.5"><CallTag status={c.status} /></span></header>
      {c.error && <ErrorNote error={c.error} className="mb-4" />}
      <div className="grid items-start gap-5 lg:grid-cols-[1fr_1.4fr]">
        <div className="space-y-5">
          <Panel title="Overview"><Facts items={[["Lead", <Link key="l" href={`/leads/${c.lead_id}`} className="font-medium underline underline-offset-2">{c.lead}</Link>], ["Phone", c.phone], ["Provider", words(c.provider)], ["Provider ID", c.provider_call_id ? <span key="p" className="font-mono text-[12px]">{c.provider_call_id}</span> : "Not assigned"], ["Attempt", c.attempt_number], ["Started", c.initiated_at ? dateTime(c.initiated_at) : "Not started"], ["Duration", duration(c.duration_seconds)], ["Outcome", c.outcome ? words(c.outcome) : "None yet"]]} /></Panel>
          <Panel title="Timeline"><ol className="space-y-2">{c.events.map((e) => <li key={e.id} className="flex gap-3"><time className="shrink-0 font-mono text-[11.5px] leading-5 text-mute">{clock(e.created_at)}</time><span className="text-soft">{e.message}</span></li>)}</ol><p className="mt-3 text-[13px] text-mute">Sarvam reports one result when a call ends. It does not report ringing or pick-up as they happen.</p></Panel>
          <Panel title="Recording">{c.recording_available && can("agent") ? <Recording id={c.id} /> : <p className="text-mute">Not available for this call.</p>}</Panel>
        </div>
        <div className="space-y-5">
          <Panel title="AI summary">{c.summary ? <div className="space-y-3"><p className="text-[17px] leading-relaxed">{c.summary.summary}</p><Facts items={[["Interest", words(c.summary.interest)], ["Collected", c.summary.collected.join(". ")], ["Next", c.summary.next_action]]} /></div> : <p className="text-mute">A summary appears after a connected call is analysed.</p>}</Panel>
          <Panel title="Transcript">{c.transcript?.length ? <ol className="space-y-4">{c.transcript.map((t, i) => <li key={i} className={cn("flex max-w-[88%] items-end gap-2", t.role === "customer" && "ml-auto flex-row-reverse")}>{t.role === "agent" ? <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-full bg-ink text-white"><Bot size={14} /></span> : <Avatar name={c.lead_name ?? "Customer"} />}<div className={cn("rounded-lg px-3 py-2", t.role === "agent" ? "bg-hover" : "border border-line")}><p className="text-[12.5px] text-mute">{t.role === "agent" ? "AI assistant" : c.lead_name ?? "Customer"}</p><p>{t.text}</p></div></li>)}</ol> : <p className="text-mute">Sarvam has not supplied a transcript.</p>}</Panel>
          <Panel title="Brief given to the assistant"><p className="whitespace-pre-wrap text-soft">{c.brief}</p></Panel>
        </div>
      </div>
    </div>
  );
}
