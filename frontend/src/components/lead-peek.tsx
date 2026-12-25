"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, ChevronDown, ChevronUp } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";
import { api } from "@/lib/api";
import { ago, dateTime, duration, LEAD_STATUSES, sourceLabel, words } from "@/lib/format";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { LeadDetail } from "@/lib/types";
import { Contact } from "./contact";
import { HandoverCard } from "./handover-card";
import { Avatar, Button, ButtonLink, CallTag, ErrorNote, Facts, Field, Sheet, Skeleton, Tag, TemperatureBadge } from "./ui";

/** One lead beside the list it came from. `ids` is that list, so the arrow keys walk through it. */
export function LeadPeek({ id, ids, show }: { id: string | null; ids: string[]; show: (id: string | null) => void }) {
  const at = id ? ids.indexOf(id) : -1;
  const before = at > 0 ? ids[at - 1] : undefined, after = at >= 0 ? ids[at + 1] : undefined;
  useEffect(() => {
    if (!id) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest?.("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
      const to = e.key === "ArrowUp" || e.key === "k" ? before : e.key === "ArrowDown" || e.key === "j" ? after : undefined;
      if (to) { e.preventDefault(); show(to); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [id, before, after, show]);

  return (
    <Sheet open={id !== null} onClose={() => id && show(null)} title="Lead"
      tools={<>
        {ids.length > 1 && at >= 0 && <><Button variant="ghost" className="px-2" aria-label="Previous lead" title="Previous lead (up arrow)" disabled={!before} onClick={() => before && show(before)}><ChevronUp size={17} /></Button><Button variant="ghost" className="px-2" aria-label="Next lead" title="Next lead (down arrow)" disabled={!after} onClick={() => after && show(after)}><ChevronDown size={17} /></Button></>}
        {id && <ButtonLink href={`/leads/${id}`} variant="ghost">Full record<ArrowUpRight size={14} /></ButtonLink>}
      </>}>
      {id && <Body key={id} id={id} />}
    </Sheet>
  );
}

function Body({ id }: { id: string }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const members = useWorkspaceInfo().data?.members ?? [];
  const { data: l, error, refetch } = useQuery({ queryKey: ["lead", id], queryFn: () => api<LeadDetail>(`/leads/${id}`) });
  const save = useMutation({ mutationFn: (body: object) => api(`/leads/${id}`, { method: "PATCH", body }), onSettled: () => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" }) });
  if (!l) return error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={9} />;
  const a = l.analysis;
  const call = l.calls[0];
  const said = l.enquiries[0];
  const waiting = l.handovers.filter((h) => h.status !== "resolved");
  const followUps = l.follow_ups.filter((f) => f.status === "open");
  const title = "heading mb-2 text-[13px]";
  return (
    <div className="space-y-6">
      <header className="flex items-start gap-3.5">
        <Avatar name={l.name ?? l.email ?? l.public_id} className="size-10 text-[14px]" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2.5"><h3 className="heading text-[19px]">{l.name ?? l.email ?? l.public_id}</h3><TemperatureBadge value={l.temperature} large /></div>
          <p className="mt-0.5 text-[13px] text-mute"><span className="font-mono text-[12px]">{l.public_id}</span> from {sourceLabel(l.source).toLowerCase()}, {ago(l.created_at)}</p>
        </div>
      </header>
      <div className="space-y-2.5"><Contact phone={l.phone} email={l.email} />{l.opted_out && <Tag tone="bad">Asked not to be called by the assistant</Tag>}</div>
      <ErrorNote error={save.error} />
      {waiting.map((h) => <HandoverCard key={h.id} h={h} compact />)}
      {said && <section><h4 className={title}>What they wrote</h4><blockquote className="whitespace-pre-wrap break-words rounded-lg bg-raised px-4 py-3 text-[15px] leading-relaxed">{said.message}</blockquote></section>}
      <section><h4 className={title}>What the AI understood</h4>
        {a ? <p className="mb-3 text-soft">{a.summary}</p> : <p className="mb-3 text-mute">Not analysed yet.</p>}
        <Facts items={[["Interested in", l.service], ["Budget", l.budget], ["Location", l.location], ["Best time", l.preferred_contact_time], ...(a ? [["Why", a.explanation], ["Still to ask", a.missing_information.join(", ") || "Nothing"]] as [string, string][] : [])]} />
      </section>
      <section className="grid gap-4 border-t border-line pt-5 sm:grid-cols-2">
        <Field label="Status"><select disabled={!can("agent") || save.isPending} value={l.status} onChange={(e) => save.mutate({ status: e.target.value })}>{LEAD_STATUSES.map((s) => <option key={s} value={s}>{words(s)}</option>)}</select></Field>
        <Field label="Owner"><select disabled={!can("agent") || save.isPending} value={l.owner_id ?? ""} onChange={(e) => save.mutate({ owner_id: e.target.value || null })}><option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
      </section>
      {(call || followUps.length > 0) && <section className="border-t border-line pt-5">
        {call && <Link href={`/calls/${call.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-2 hover:bg-hover"><span className="flex items-center gap-3"><span className="font-medium">Last call</span><CallTag status={call.status} /></span><span className="text-[13px] text-mute">{duration(call.duration_seconds)}, {dateTime(call.created_at)}</span></Link>}
        {followUps.map((f) => <p key={f.id} className="flex items-baseline justify-between gap-3 py-2"><span className="font-medium">{f.title}</span><span className="shrink-0 text-[13px] text-mute">Due {dateTime(f.due_at)}</span></p>)}
      </section>}
    </div>
  );
}
