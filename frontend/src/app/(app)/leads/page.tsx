"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Columns3, Inbox, List, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useDeferredValue, useEffect, useState } from "react";
import { LeadBoard } from "@/components/lead-board";
import { LeadPeek } from "@/components/lead-peek";
import { Avatar, Button, ButtonLink, CallTag, Empty, ErrorNote, Page, Skeleton, Tabs, Tag, TemperatureBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, cn, sourceLabel } from "@/lib/format";
import { usePeek } from "@/lib/peek";
import { useWorkspaceInfo } from "@/lib/session";
import type { Lead } from "@/lib/types";

const FILTERS = [["all", "All"], ["hot", "Hot"], ["warm", "Warm"], ["cold", "Cold"], ["needs_review", "Needs review"], ["awaiting_call", "Awaiting call"], ["call_completed", "Call completed"], ["human_follow_up", "Human follow-up"]] as [string, string][];
/** Reached from the dashboard. They get a tab only while in use. */
const MORE: Record<string, string> = { qualified: "Hot or warm", called: "Called", won: "Won" };
const PAGE = 25;
const VIEW = "pickup.leads-view";

function voice(l: Lead) {
  if (l.call_status) return <CallTag status={l.call_status} />;
  if (l.run_state === "WAITING_FOR_CONFIGURATION") return <Tag tone="warn">Needs setup</Tag>;
  if (l.run_state === "WAITING_FOR_APPROVAL") return <Tag tone="warn">Needs approval</Tag>;
  return <span className="text-mute">No call</span>;
}

function Leads() {
  const router = useRouter();
  const params = useSearchParams();
  const wanted = params.get("filter") ?? "all";
  const [filter, setFilter] = useState(FILTERS.some(([k]) => k === wanted) || MORE[wanted] ? wanted : "all");
  const day = params.get("day"), days = params.get("days");
  const period = day ? new Date(`${day}T00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) : days ? (days === "1" ? "Today" : `Last ${days} days`) : null;
  const [lead, peek] = usePeek();
  const [view, setView] = useState<"list" | "board">("list");
  useEffect(() => { if (localStorage.getItem(VIEW) === "board") setView("board"); }, []);
  const show = (v: "list" | "board") => { localStorage.setItem(VIEW, v); setView(v); };
  const [text, setText] = useState("");
  const [page, setPage] = useState(0);
  const q = useDeferredValue(text.trim());
  const members = useWorkspaceInfo().data?.members ?? [];
  const query = new URLSearchParams({ filter, q, ...(day && { day }), ...(days && { days }) }).toString();
  const { data, error, refetch } = useQuery({ queryKey: ["leads", query, page], enabled: view === "list", placeholderData: keepPreviousData, queryFn: () => api<{ items: Lead[]; total: number }>(`/leads?${query}&limit=${PAGE}&offset=${page * PAGE}`) });
  const th = "whitespace-nowrap px-3 py-2 text-left text-[12.5px] font-normal text-mute first:pl-4";
  const td = "px-3 py-2.5 align-middle first:pl-4";
  return (
    <Page title="All leads" action={
      <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
        <div className="relative min-w-0 flex-1 sm:w-60"><Search size={15} aria-hidden className="absolute left-3 top-[11px] text-mute" /><input type="search" aria-label="Search leads" placeholder="Name, contact or enquiry" value={text} onChange={(e) => { setText(e.target.value); setPage(0); }} className="control pl-9" /></div>
        <div role="group" aria-label="View" className="flex rounded-md bg-hover p-0.5">{([["list", "List", List], ["board", "Board", Columns3]] as const).map(([k, label, Icon]) => <button key={k} type="button" aria-pressed={view === k} onClick={() => show(k)} className={cn("flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[13px] font-medium text-mute", view === k && "bg-surface text-fg shadow-[0_1px_2px_rgb(23_24_28/0.12)]")}><Icon size={15} />{label}</button>)}</div>
      </div>}>
      <div className="flex flex-wrap items-center gap-2">
        <Tabs label="Filter leads" value={filter} onChange={(v) => { setFilter(v); setPage(0); }} options={MORE[filter] ? [...FILTERS, [filter, MORE[filter]]] : FILTERS} />
        {period && <Button aria-label={`${period}. Show leads from any time`} onClick={() => { setPage(0); router.replace("/leads"); }}>{period}<X size={14} className="text-mute" /></Button>}
      </div>
      {view === "board" ? <div className="mt-4"><LeadBoard query={query} onPeek={peek} /></div> : <>
      <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface shadow-card">
        {error && !data ? <ErrorNote error={error} retry={() => refetch()} className="m-4" /> : !data ? <Skeleton rows={8} /> : data.items.length === 0 ? (
          filter === "all" && !q && !period ? <Empty icon={Inbox} title="No leads yet" action={<ButtonLink href="/workspace">Open the lead workspace</ButtonLink>}>Leads appear when someone submits your form or emails you.</Empty> : <Empty title="No leads match">Try another search or filter.</Empty>
        ) : (
          <>
          <ul className="divide-y divide-line md:hidden">{data.items.map((l) => (
            <li key={l.id}><Link href={`/leads/${l.id}`} className="flex items-start gap-3 px-4 py-4 active:bg-raised"><Avatar name={l.name ?? l.email ?? "?"} /><span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-2"><span className="truncate font-semibold">{l.name ?? l.email ?? "Unknown"}</span><TemperatureBadge value={l.temperature} /></span><span className="mt-1 line-clamp-2 text-[14px] text-soft">{l.enquiry}</span><span className="mt-1 block text-[12.5px] text-mute">{sourceLabel(l.source)}, {ago(l.created_at)}</span></span></Link></li>))}</ul>
          <table className="hidden w-full min-w-[1020px] text-[13.5px] md:table">
            <thead className="border-b border-line"><tr>{["Customer", "Source", "Enquiry", "Temperature", "AI summary", "Voice", "Owner", "Next action", "Created"].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">
              {data.items.map((l) => (
                <tr key={l.id} onClick={() => peek(l.id)} className="cursor-pointer transition-colors hover:bg-raised">
                  <td className={td}><div className="flex items-center gap-3"><Avatar name={l.name ?? l.email ?? "?"} /><div><Link href={`/leads/${l.id}`} onClick={(e) => e.stopPropagation()} className="block max-w-48 truncate font-medium hover:underline">{l.name ?? l.email ?? "Unknown"}</Link><div className="font-mono text-[12px] text-mute">{l.public_id}</div></div></div></td>
                  <td className={td}>{sourceLabel(l.source)}</td>
                  <td className={td}><p className="line-clamp-2 max-w-48 text-soft">{l.enquiry}</p></td>
                  <td className={td}><TemperatureBadge value={l.temperature} /></td>
                  <td className={td}><p className="line-clamp-2 max-w-56 text-soft">{l.summary ?? "—"}</p></td>
                  <td className={td}>{voice(l)}</td>
                  <td className={td}>{members.find((x) => x.id === l.owner_id)?.name ?? <span className="text-mute">Unassigned</span>}</td>
                  <td className={td}><p className="line-clamp-2 max-w-44 text-soft">{l.next_action ?? "—"}</p></td>
                  <td className={`${td} whitespace-nowrap text-mute`}>{ago(l.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </>
        )}
      </div>
      {data && data.total > PAGE && <div className="mt-3 flex items-center justify-end gap-2 text-mute"><span>{page * PAGE + 1} to {Math.min(data.total, (page + 1) * PAGE)} of {data.total}</span><Button disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button><Button disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(page + 1)}>Next</Button></div>}
      </>}
      <LeadPeek id={lead} ids={data?.items.map((l) => l.id) ?? []} show={peek} />
    </Page>
  );
}

export default function LeadsPage() {
  return <Suspense fallback={<Page title="All leads"><Skeleton rows={8} /></Page>}><Leads /></Suspense>;
}
