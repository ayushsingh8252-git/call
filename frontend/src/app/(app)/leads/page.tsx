"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Columns3, Inbox, List, Search } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useDeferredValue, useEffect, useState } from "react";
import { LeadBoard } from "@/components/lead-board";
import { Avatar, Button, ButtonLink, CallTag, Empty, ErrorNote, Page, Skeleton, Tabs, Tag, TemperatureBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, cn, sourceLabel } from "@/lib/format";
import { useWorkspaceInfo } from "@/lib/session";
import type { Lead } from "@/lib/types";

const FILTERS = [["all", "All"], ["hot", "Hot"], ["warm", "Warm"], ["cold", "Cold"], ["needs_review", "Needs review"], ["awaiting_call", "Awaiting call"], ["call_completed", "Call completed"], ["human_follow_up", "Human follow-up"]] as [string, string][];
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
  const wanted = useSearchParams().get("filter");
  const [filter, setFilter] = useState(FILTERS.some(([k]) => k === wanted) ? wanted! : "all");
  const [view, setView] = useState<"list" | "board">("list");
  useEffect(() => { if (localStorage.getItem(VIEW) === "board") setView("board"); }, []);
  const show = (v: "list" | "board") => { localStorage.setItem(VIEW, v); setView(v); };
  const [text, setText] = useState("");
  const [page, setPage] = useState(0);
  const q = useDeferredValue(text.trim());
  const members = useWorkspaceInfo().data?.members ?? [];
  const { data, error, refetch } = useQuery({ queryKey: ["leads", filter, q, page], enabled: view === "list", placeholderData: keepPreviousData, queryFn: () => api<{ items: Lead[]; total: number }>(`/leads?filter=${filter}&q=${encodeURIComponent(q)}&limit=${PAGE}&offset=${page * PAGE}`) });
  const th = "whitespace-nowrap px-3 py-2 text-left text-[12.5px] font-normal text-mute first:pl-4";
  const td = "px-3 py-2.5 align-middle first:pl-4";
  return (
    <Page title="All leads" action={
      <div className="flex w-full flex-wrap items-center gap-3 sm:w-auto">
        <div className="relative min-w-0 flex-1 sm:w-60"><Search size={15} aria-hidden className="absolute left-3 top-[11px] text-mute" /><input type="search" aria-label="Search leads" placeholder="Name, contact or enquiry" value={text} onChange={(e) => { setText(e.target.value); setPage(0); }} className="control pl-9" /></div>
        <div role="group" aria-label="View" className="flex rounded-md bg-hover p-0.5">{([["list", "List", List], ["board", "Board", Columns3]] as const).map(([k, label, Icon]) => <button key={k} type="button" aria-pressed={view === k} onClick={() => show(k)} className={cn("flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[13px] font-medium text-mute", view === k && "bg-surface text-fg shadow-[0_1px_2px_rgb(23_24_28/0.12)]")}><Icon size={15} />{label}</button>)}</div>
      </div>}>
      <Tabs label="Filter leads" value={filter} onChange={(v) => { setFilter(v); setPage(0); }} options={FILTERS} />
      {view === "board" ? <div className="mt-4"><LeadBoard filter={filter} q={q} /></div> : <>
      <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface shadow-card">
        {error && !data ? <ErrorNote error={error} retry={() => refetch()} className="m-4" /> : !data ? <Skeleton rows={8} /> : data.items.length === 0 ? (
          filter === "all" && !q ? <Empty icon={Inbox} title="No leads yet" action={<ButtonLink href="/workspace">Open the lead workspace</ButtonLink>}>Leads appear when someone submits your form or emails you.</Empty> : <Empty title="No leads match">Try another search or filter.</Empty>
        ) : (
          <>
          <ul className="divide-y divide-line md:hidden">{data.items.map((l) => (
            <li key={l.id}><Link href={`/leads/${l.id}`} className="flex items-start gap-3 px-4 py-4 active:bg-raised"><Avatar name={l.name ?? l.email ?? "?"} /><span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-2"><span className="truncate font-semibold">{l.name ?? l.email ?? "Unknown"}</span><TemperatureBadge value={l.temperature} /></span><span className="mt-1 line-clamp-2 text-[14px] text-soft">{l.enquiry}</span><span className="mt-1 block text-[12.5px] text-mute">{sourceLabel(l.source)}, {ago(l.created_at)}</span></span></Link></li>))}</ul>
          <table className="hidden w-full min-w-[1020px] text-[13.5px] md:table">
            <thead className="border-b border-line"><tr>{["Customer", "Source", "Enquiry", "Temperature", "AI summary", "Voice", "Owner", "Next action", "Created"].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">
              {data.items.map((l) => (
                <tr key={l.id} onClick={() => router.push(`/leads/${l.id}`)} className="cursor-pointer transition-colors hover:bg-raised">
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
    </Page>
  );
}

export default function LeadsPage() {
  return <Suspense fallback={<Page title="All leads"><Skeleton rows={8} /></Page>}><Leads /></Suspense>;
}
