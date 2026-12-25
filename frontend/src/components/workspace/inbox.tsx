"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, Paperclip, RefreshCw, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { api } from "@/lib/api";
import { ago, cn, dateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Email, Integrations } from "@/lib/types";
import { Avatar, Button, ButtonLink, Empty, ErrorNote, Panel, Sheet, Skeleton, Tabs, Tag, TemperatureBadge } from "../ui";

type Filter = "all" | "unread" | "leads" | "ignored";
const SAMPLES = [["enquiry", "Property enquiry"], ["no_phone", "Enquiry without a phone number"], ["newsletter", "Newsletter"]] as const;

export function EmailState({ email }: { email: Email }) {
  switch (email.processing_status) {
    case "processing": return <Tag tone="accent">Processing</Tag>;
    case "processed": return <span className="flex items-center gap-2"><span className="font-mono text-[12px] text-soft">{email.lead}</span><TemperatureBadge value={email.temperature} /></span>;
    case "ignored": return <Tag>Not an enquiry</Tag>;
    case "failed": return <Tag tone="bad">Processing failed</Tag>;
    default: return <Tag>Not processed</Tag>;
  }
}

export function InboxPanel() {
  const { workspace, can } = useSession();
  const qc = useQueryClient();
  const [filter, setFilter] = useState<Filter>("all");
  const [text, setText] = useState("");
  const q = useDeferredValue(text.trim());
  const [openId, setOpenId] = useState<string | null>(null);
  const emails = useQuery({
    queryKey: ["emails", filter, q], placeholderData: keepPreviousData,
    queryFn: () => api<{ items: Email[]; unread: number }>(`/emails?filter=${filter}&q=${encodeURIComponent(q)}`),
  });
  const integrations = useQuery({ queryKey: ["static", "integrations"], queryFn: () => api<Integrations>("/integrations") });
  const gmail = integrations.data?.gmail;
  const refresh = useMutation({
    mutationFn: async () => { if (gmail?.connected) await api("/emails/sync", { method: "POST" }); },
    onSettled: () => qc.invalidateQueries({ queryKey: ["emails"] }),
  });
  const demo = useMutation({ mutationFn: (sample: string) => api("/emails/demo", { method: "POST", body: { sample } }) });
  const items = emails.data?.items ?? [];
  const unread = emails.data?.unread ?? 0;

  return (
    <Panel className="flex min-h-[420px] flex-col xl:min-h-0" bodyClass="flex min-h-0 flex-1 flex-col p-0"
      title={<span className="flex items-baseline gap-2">Email inbox{unread > 0 && <span className="font-sans text-[13px] font-medium tracking-normal text-accent">{unread} unread</span>}</span>}
      action={<Button variant="ghost" className="px-2" aria-label="Refresh inbox" title="Refresh" onClick={() => refresh.mutate()}><RefreshCw size={14} className={cn(refresh.isPending && "animate-spin")} /></Button>}>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
        <div className="relative min-w-36 flex-1">
          <Search size={13} className="absolute left-3 top-3 text-mute" aria-hidden />
          <input type="search" aria-label="Search email" placeholder="Search" value={text} onChange={(e) => setText(e.target.value)} className="control pl-8" />
        </div>
        <Tabs label="Filter email" value={filter} onChange={setFilter} options={[["all", "All"], ["unread", "Unread"], ["leads", "Leads"], ["ignored", "Ignored"]]} />
      </div>
      <ErrorNote error={refresh.error ?? demo.error ?? (gmail?.error ? new Error(gmail.error) : null)} className="m-3" />
      <div className="min-h-0 flex-1 overflow-y-auto">
        {emails.error && !emails.data ? <ErrorNote error={emails.error} retry={() => emails.refetch()} className="m-3" />
          : !emails.data ? <Skeleton rows={6} />
          : items.length === 0 ? (
            q || filter !== "all" ? <Empty title="No matching email">Try another search or filter.</Empty>
              : workspace.is_demo ? <Empty icon={Mail} title="The demo inbox is empty">Add a sample email below. It runs through the same workflow as real mail.</Empty>
              : gmail && !gmail.connected ? <Empty title="No mailbox connected" icon={Mail} action={<ButtonLink href="/integrations">Connect Gmail</ButtonLink>}>New email will appear here and be processed on its own.</Empty>
              : <Empty title="No email yet">New messages appear here as they arrive.</Empty>)
          : (
            <ul className="divide-y divide-line">
              {items.map((e) => (
                <li key={e.id}>
                  <button type="button" onClick={() => setOpenId(e.id)} className="group flex w-full gap-3 px-4 py-3 text-left transition-colors hover:bg-raised">
                    <span className="relative"><Avatar name={e.from_name ?? e.from_email} />{!e.is_read && <span className="absolute -right-0.5 -top-0.5 size-2.5 rounded-full border-2 border-surface bg-accent"><span className="sr-only">Unread</span></span>}</span>
                    <span className="block min-w-0 flex-1">
                    <span className="flex items-baseline justify-between gap-3">
                      <span className={cn("truncate", e.is_read ? "text-soft" : "font-medium")}>{e.from_name ?? e.from_email}{e.from_name && <span className="ml-2 text-[12px] font-normal text-mute">{e.from_email}</span>}</span>
                      <time dateTime={e.received_at} className="shrink-0 text-[12px] text-mute">{ago(e.received_at)}</time>
                    </span>
                    <span className="mt-0.5 flex items-center gap-1.5 truncate text-[13px]">{e.has_attachments && <Paperclip size={12} className="shrink-0 text-mute" aria-label="Has attachments" />}<span className="truncate">{e.subject || "(no subject)"}</span></span>
                    <span className="mt-0.5 block truncate text-[12.5px] text-mute">{e.snippet}</span>
                    <span className="mt-1.5 flex items-center gap-3"><EmailState email={e} />{e.is_demo && <span className="text-[12px] text-mute">Demo</span>}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
      </div>
      {workspace.is_demo && can("agent") && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2.5">
          <span className="mr-1 text-[12.5px] text-mute">Add demo email</span>
          {SAMPLES.map(([key, label]) => <Button key={key} busy={demo.isPending && demo.variables === key} disabled={demo.isPending} onClick={() => demo.mutate(key)} className="min-h-7 px-2.5 text-[12.5px]">{label}</Button>)}
        </div>
      )}
      <EmailSheet id={openId} onClose={() => setOpenId(null)} />
    </Panel>
  );
}

function EmailSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { can } = useSession();
  const qc = useQueryClient();
  const { data: e, error } = useQuery({
    queryKey: ["email", id], enabled: !!id,
    queryFn: async () => { const r = await api<Email>(`/emails/${id}`); void qc.invalidateQueries({ queryKey: ["emails"] }); return r; },
  });
  const process = useMutation({ mutationFn: () => api(`/emails/${id}/process`, { method: "POST" }) });
  return (
    <Sheet open={!!id} onClose={onClose} title={e?.subject || "Email"}>
      <ErrorNote error={error ?? process.error} className="mb-4" />
      {!e ? !error && <Skeleton /> : (
        <article className="space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div><p className="font-medium">{e.from_name ?? e.from_email}</p><p className="text-[12.5px] text-mute">{e.from_email}</p><p className="text-[12.5px] text-mute">To {e.recipients?.join(", ") || "undisclosed recipients"}</p></div>
            <time className="text-[12.5px] text-mute">{dateTime(e.received_at)}</time>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-raised px-4 py-3">
            <div><EmailState email={e} />{e.relevance_reason && <p className="mt-1 text-[12.5px] text-mute">{e.relevance_reason}</p>}</div>
            {e.lead_id ? <Link href={`/leads/${e.lead_id}`} className="font-medium underline underline-offset-2">Open lead</Link>
              : e.processing_status !== "processing" && can("agent") && <Button busy={process.isPending} onClick={() => process.mutate()}>Process as enquiry</Button>}
          </div>
          {/* Plain text only: HTML from outside is never rendered. */}
          <div className="whitespace-pre-wrap break-words leading-relaxed">{e.body_text || <span className="text-mute">This message has no text.</span>}</div>
          {!!e.attachments?.length && <div><p className="mb-1.5 text-[12.5px] text-mute">Attachments, not downloaded</p><ul className="space-y-1">{e.attachments.map((a, i) => <li key={i} className="flex items-center gap-2 text-soft"><Paperclip size={13} />{a.name}<span className="text-[12px] text-mute">{Math.max(1, Math.round(a.size / 1024))} KB</span></li>)}</ul></div>}
        </article>
      )}
    </Sheet>
  );
}
