"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, PartyPopper } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { HandoverCard } from "@/components/handover-card";
import { Button, Empty, ErrorNote, Page, Panel, Skeleton, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { cn, dateTime } from "@/lib/format";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { FollowUp, Handover } from "@/lib/types";

/** Hot leads first. The sort is stable, so the earliest deadline still leads within each group. */
const rank = (h: Handover) => { const i = ["HOT", "NEEDS_REVIEW", "WARM", "COLD"].indexOf(h.context.temperature ?? "COLD"); return i < 0 ? 3 : i; };

export default function FollowUpsPage() {
  const qc = useQueryClient();
  const { can } = useSession();
  const [view, setView] = useState<"open" | "done">("open");
  const members = useWorkspaceInfo().data?.members ?? [];
  const handovers = useQuery({ queryKey: ["handovers", view], queryFn: () => api<{ items: Handover[] }>(`/handovers?status=${view === "open" ? "active" : "resolved"}`) });
  const followUps = useQuery({ queryKey: ["follow-ups", view], queryFn: () => api<{ items: FollowUp[] }>(`/follow-ups?status=${view}`) });
  const patch = useMutation({ mutationFn: ({ id, status }: { id: string; status: string }) => api(`/follow-ups/${id}`, { method: "PATCH", body: { status } }), onSettled: () => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" }) });
  return (
    <Page title="Follow-ups" intro="Work that needs a person." action={<Tabs label="Show" value={view} onChange={setView} options={[["open", "Open"], ["done", "Finished"]]} />}>
      <ErrorNote error={handovers.error ?? followUps.error ?? patch.error} className="mb-4" />
      <div className="grid items-start gap-6 lg:grid-cols-[1.4fr_1fr]">
        <section aria-labelledby="handovers"><h2 id="handovers" className="heading mb-2.5 text-[14px]">Handovers from the AI</h2>
          {!handovers.data ? <Skeleton /> : handovers.data.items.length ? <div className="space-y-4">{[...handovers.data.items].sort((a, b) => rank(a) - rank(b)).map((h) => <HandoverCard key={h.id} h={h} />)}</div> : <div className="rounded-lg border border-line bg-surface shadow-card"><Empty icon={PartyPopper} title={view === "open" ? "Nothing waiting for you" : "No resolved handovers"} /></div>}
        </section>
        <section aria-labelledby="scheduled"><h2 id="scheduled" className="heading mb-2.5 text-[14px]">Scheduled follow-ups</h2>
          <Panel bodyClass="p-0 pt-0">{!followUps.data ? <Skeleton /> : followUps.data.items.length ? <ul className="divide-y divide-line">{followUps.data.items.map((f) => (
            <li key={f.id} className="flex items-start justify-between gap-3 px-5 py-4"><div className="min-w-0"><p className="font-semibold">{f.title}</p><p className="text-[13px] text-mute"><Link href={`/leads/${f.lead_id}`} className="hover:text-fg">{f.lead_name ?? f.lead}</Link>, {members.find((m) => m.id === f.assignee_id)?.name ?? "unassigned"}</p><p className={cn("text-[13px]", f.status === "open" && new Date(f.due_at) < new Date() ? "text-bad" : "text-mute")}>Due {dateTime(f.due_at)}</p>{f.note && <p className="mt-1 text-soft">{f.note}</p>}</div>
              {can("agent") && <Button disabled={patch.isPending} onClick={() => patch.mutate({ id: f.id, status: view === "open" ? "done" : "open" })}>{view === "open" ? "Done" : "Reopen"}</Button>}</li>))}</ul> : <Empty icon={CalendarClock} title={view === "open" ? "No follow-ups due" : "None finished yet"}>{view === "open" ? "Add one from any lead." : undefined}</Empty>}</Panel>
        </section>
      </div>
    </Page>
  );
}
