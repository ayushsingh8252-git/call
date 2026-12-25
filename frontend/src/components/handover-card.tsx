"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Mail, Phone } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { cn, dateTime } from "@/lib/format";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { Handover } from "@/lib/types";
import { Avatar, Button, ErrorNote, TemperatureBadge } from "./ui";

export function HandoverCard({ h, compact }: { h: Handover; compact?: boolean }) {
  const qc = useQueryClient();
  const { me, can } = useSession();
  const members = useWorkspaceInfo().data?.members ?? [];
  const act = useMutation({ mutationFn: (body: object) => api(`/handovers/${h.id}`, { method: "PATCH", body }), onSettled: () => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" }) });
  const solo = compact && members.length < 2; // nobody to hand it to, so it is only ever done or not
  const late = h.status !== "resolved" && new Date(h.due_at).getTime() < Date.now();
  const mine = h.assigned_to === me.id && h.status === "accepted";
  const c = h.context.customer;
  return (
    <article className={cn("rounded-lg border bg-surface p-4", compact ? "border-line-strong" : "border-line")}>
      <div className="flex flex-wrap items-center gap-3">
        {!compact && <Avatar name={h.lead_name ?? h.lead} className="size-8 text-[12px]" />}
        <div className="min-w-0 flex-1">
          <h3 className="heading text-[14.5px]">{compact ? "Needs a person" : <Link href={`/leads/${h.lead_id}`} className="hover:underline">{h.lead_name ?? h.lead}</Link>}</h3>
          <p className="text-[13px] text-mute">{h.reason}</p>
        </div>
        {!compact && <TemperatureBadge value={h.context.temperature} />}
      </div>
      {!compact && h.context.summary && <p className="mt-3 text-soft">{h.context.summary}</p>}
      <p className="mt-3 flex items-start gap-2 rounded-md bg-hover px-3 py-2 font-medium"><ArrowRight size={15} className="mt-0.5 shrink-0" aria-hidden /><span><span className="sr-only">Next: </span>{h.recommended_action}</span></p>
      {!compact && (c.phone || c.email) && <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[13.5px] text-soft">{c.phone && <a href={`tel:${c.phone}`} className="flex items-center gap-1.5 hover:text-fg"><Phone size={14} />{c.phone}</a>}{c.email && <a href={`mailto:${c.email}`} className="flex min-w-0 items-center gap-1.5 break-all hover:text-fg"><Mail size={14} />{c.email}</a>}</div>}
      {h.status !== "resolved" && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {can("agent") && <>
            {!mine && !solo && <Button variant="primary" busy={act.isPending} onClick={() => act.mutate({ action: "accept" })}>Take over</Button>}
            <Button variant={solo ? "primary" : "secondary"} disabled={act.isPending} onClick={() => act.mutate({ action: "resolve" })}>{solo ? "Done" : "Mark resolved"}</Button>
            {!solo && <select aria-label="Assign to" value={h.assigned_to ?? ""} disabled={act.isPending} onChange={(e) => act.mutate({ action: "assign", assignee_id: e.target.value || null })} className="control w-auto py-1 text-[13px]"><option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>}
          </>}
          <span className={cn("text-[13px] sm:ml-auto", late ? "font-medium text-bad" : "text-mute")}>{late ? "Overdue since" : "Due"} {dateTime(h.due_at)}</span>
        </div>)}
      {h.status === "resolved" && can("agent") && <Button className="mt-4" busy={act.isPending} onClick={() => act.mutate({ action: "reopen" })}>Reopen</Button>}
      <ErrorNote error={act.error} className="mt-3" />
    </article>
  );
}
