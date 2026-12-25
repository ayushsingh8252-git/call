"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Mail, Phone, PhoneCall } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { HandoverCard } from "@/components/handover-card";
import { Avatar, Button, CallTag, Empty, ErrorNote, Facts, Field, Panel, Sheet, Skeleton, Tag, TEMPERATURE, TemperatureBadge } from "@/components/ui";
import { Feed, RunControls, Track } from "@/components/workspace/operations";
import { api } from "@/lib/api";
import { cn, dateTime, duration, sourceLabel, words } from "@/lib/format";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { LeadDetail } from "@/lib/types";

const STATUSES = ["new", "qualified", "contacted", "human_follow_up", "won", "lost", "closed"];

export default function LeadPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const { can } = useSession();
  const members = useWorkspaceInfo().data?.members ?? [];
  const [sheet, setSheet] = useState<"edit" | "consent" | "follow-up" | null>(null);
  const { data: l, error, refetch } = useQuery({ queryKey: ["lead", id], queryFn: () => api<LeadDetail>(`/leads/${id}`) });
  const save = useMutation({
    mutationFn: ({ path = "", method = "POST", body }: { path?: string; method?: string; body?: unknown }) => api(`/leads/${id}${path}`, { method, body }),
    onSuccess: () => { setSheet(null); void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "static" }); },
  });
  const open = (s: typeof sheet) => { save.reset(); setSheet(s); };
  const submit = (fn: (f: Record<string, string>) => Parameters<typeof save.mutate>[0]) => (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(fn(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>)); };

  if (!l) return <div className="p-6">{error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={10} />}</div>;
  const editable = can("agent");
  const run = l.runs[0];
  const busy = l.runs.some((r) => !r.finished_at);
  const a = l.analysis;

  return (
    <div className="mx-auto w-full max-w-[1360px] px-4 py-5 sm:px-6">
      <Link href="/leads" className="inline-flex items-center gap-1 text-[13.5px] text-mute hover:text-fg"><ArrowLeft size={14} />All leads</Link>
      <header className="mb-5 mt-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <Avatar name={l.name ?? l.email ?? l.public_id} className="size-10 text-[14px]" />
          <div className="min-w-0 flex-1 basis-64">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2"><h1 className="heading text-[20px]">{l.name ?? l.email ?? l.public_id}</h1><TemperatureBadge value={l.temperature} large />{l.is_demo && <Tag>Demo lead</Tag>}{l.opted_out && <Tag tone="bad">Opted out of calls</Tag>}</div>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-soft"><span className="font-mono text-[13px] text-mute">{l.public_id}</span>{l.phone && <a href={`tel:${l.phone}`} className="flex items-center gap-1.5 hover:text-fg"><Phone size={14} aria-hidden /><span className="sr-only">Call</span>{l.phone}</a>}{l.email && <a href={`mailto:${l.email}`} className="flex min-w-0 items-center gap-1.5 break-all hover:text-fg"><Mail size={14} aria-hidden /><span className="sr-only">Email</span>{l.email}</a>}</p>
          </div>
          {editable && <div className="flex flex-wrap gap-2">
            <Button onClick={() => open("follow-up")}>Add follow-up</Button><Button onClick={() => open("edit")}>Edit</Button>
            <Button variant="primary" disabled={busy || l.opted_out || !l.phone} busy={save.isPending && save.variables?.path === "/call"} title={busy ? "A workflow is already active" : l.phone ? undefined : "Add a phone number first"} onClick={() => save.mutate({ path: "/call" })}><PhoneCall size={15} />Request AI call</Button>
          </div>}
        </div>
      </header>
      {!sheet && <ErrorNote error={save.error} className="mb-4" />}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Panel title="Customer">
            <Facts items={[["Phone", l.phone], ["Email", l.email], ["Interested in", l.service], ["Budget", l.budget], ["Location", l.location], ["Best time", l.preferred_contact_time], ["Source", sourceLabel(l.source)], ["Created", dateTime(l.created_at)]]} />
            <div className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-1">
              <Field label="Status"><select disabled={!editable} value={l.status} onChange={(e) => save.mutate({ method: "PATCH", body: { status: e.target.value } })}>{STATUSES.map((s) => <option key={s} value={s}>{words(s)}</option>)}</select></Field>
              <Field label="Owner"><select disabled={!editable} value={l.owner_id ?? ""} onChange={(e) => save.mutate({ method: "PATCH", body: { owner_id: e.target.value || null } })}><option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
            </div>
          </Panel>
          <Panel title="Permission to call">
            {l.consent ? <><Tag tone={l.consent.granted ? "ok" : "warn"}>{l.consent.granted ? "Customer agreed to calls" : "Customer did not agree to calls"}</Tag><p className="mt-1.5 text-[13px] text-mute">{dateTime(l.consent.created_at)}: “{l.consent.wording}”</p></> : <p className="text-mute">No consent recorded{l.phone ? "" : ". Add a phone number first"}.</p>}
            {editable && l.phone && !l.opted_out && <div className="mt-3 flex flex-wrap gap-2">{!l.consent?.granted && <Button onClick={() => open("consent")}>Record consent</Button>}<Button variant="danger" onClick={() => confirm("Add this number to the opt-out list? It will never be called.") && save.mutate({ path: "/opt-out" })}>Opt out</Button></div>}
          </Panel>
        </div>
        <div className="space-y-5">
          {l.handovers.filter((h) => h.status !== "resolved").map((h) => <HandoverCard key={h.id} h={h} compact />)}
          <Panel title="AI analysis" action={a && <span className="flex items-center gap-2 text-[13px] text-mute"><span aria-hidden className="h-1.5 w-16 overflow-hidden rounded-full bg-hover"><span className="block h-full rounded-full bg-ink" style={{ width: `${a.confidence * 100}%` }} /></span>{Math.round(a.confidence * 100)}% confidence</span>}>
            {!a ? <p className="text-mute">Not analysed yet.</p> : (
              <div className="space-y-3">
                <p className="text-[17px] leading-relaxed">{a.summary}</p>
                <Facts items={[["Intent", words(a.intent)], ["Why", a.explanation], ["Missing", a.missing_information.join(", ") || "Nothing"], ["Call brief", a.call_brief], ["Suggested", words(a.recommended_action)]]} />
                {a.policy_notes.length > 0 && <p className="rounded-md bg-hover px-3 py-2 text-[13px] text-soft">Adjusted by rules: {a.policy_notes.join(". ")}</p>}
                <p className="text-[12px] text-mute">{a.model}, prompt {a.prompt_version}</p>
              </div>)}
          </Panel>
          <Panel title="Original enquiries" bodyClass="divide-y divide-line p-0">
            {l.enquiries.map((e) => <div key={e.id} className="px-4 py-3.5"><p className="mb-1 text-[13px] text-mute">{sourceLabel(e.source)}, {dateTime(e.created_at)}{e.payload.subject ? `: ${String(e.payload.subject)}` : ""}</p><p className="whitespace-pre-wrap break-words">{e.message}</p></div>)}
          </Panel>
          <Panel title="Calls" bodyClass="p-0">
            {l.calls.length === 0 ? <p className="px-4 py-4 text-mute">No calls placed.</p> : <ul className="divide-y divide-line">{l.calls.map((c) => <li key={c.id}><Link href={`/calls/${c.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-raised"><CallTag status={c.status} /><span className="text-[13px] text-mute">{duration(c.duration_seconds)}, {dateTime(c.created_at)}</span></Link></li>)}</ul>}
          </Panel>
          <Panel title="Follow-ups" bodyClass="p-0">
            {l.follow_ups.length === 0 ? <p className="px-4 py-4 text-mute">None scheduled.</p> : <ul className="divide-y divide-line">{l.follow_ups.map((f) => <li key={f.id} className="px-4 py-3"><p className={f.status === "open" ? "" : "text-mute line-through"}>{f.title}</p><p className="text-[13px] text-mute">Due {dateTime(f.due_at)}</p></li>)}</ul>}
          </Panel>
        </div>
        <div className="space-y-5">
          {run && <Panel title="Latest workflow"><Track steps={run.steps} /><div className="mt-3 empty:hidden"><RunControls run={run} /></div></Panel>}
          <Panel title="Event history">{l.events.length ? <Feed events={l.events} className="max-h-96 overflow-y-auto" /> : <Empty title="No events yet" />}</Panel>
        </div>
      </div>
      <Sheet open={sheet !== null} onClose={() => setSheet(null)} title={{ edit: "Edit lead", consent: "Record consent", "follow-up": "Add follow-up" }[sheet ?? "edit"]}>
        <ErrorNote error={save.error} className="mb-4" />
        {sheet === "edit" && <form className="space-y-3.5" onSubmit={submit((f) => ({ method: "PATCH", body: Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v.trim() || null])) }))}>
          {(["name", "phone", "email", "budget", "location"] as const).map((k) => <Field key={k} label={words(k)}><input name={k} defaultValue={l[k] ?? ""} /></Field>)}
          <Button type="submit" variant="primary" busy={save.isPending}>Save changes</Button></form>}
        {sheet === "consent" && <form className="space-y-3.5" onSubmit={submit((f) => ({ path: "/consent", body: { note: f.note } }))}>
          <p className="text-soft">Only record consent the customer actually gave for {l.phone}. Your name is stored with it.</p>
          <Field label="How and when did they agree?"><textarea name="note" rows={3} required minLength={5} placeholder="Agreed by email on 24 December" /></Field>
          <Button type="submit" variant="primary" busy={save.isPending}>Record consent</Button></form>}
        {sheet === "follow-up" && <form className="space-y-3.5" onSubmit={submit((f) => ({ path: "/follow-ups", body: { title: f.title, note: f.note, due_at: new Date(f.due_at).toISOString(), assignee_id: f.assignee_id || null } }))}>
          <Field label="What needs to happen?"><input name="title" required minLength={2} maxLength={200} /></Field><Field label="Due"><input name="due_at" type="datetime-local" required /></Field>
          <Field label="Assigned to"><select name="assignee_id" defaultValue={l.owner_id ?? ""}><option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
          <Field label="Note" optional><textarea name="note" rows={3} /></Field><Button type="submit" variant="primary" busy={save.isPending}>Add follow-up</Button></form>}
      </Sheet>
    </div>
  );
}
