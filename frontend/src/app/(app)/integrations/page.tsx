"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, Mail, PhoneCall, Sparkles, Zap, type LucideIcon } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent, type ReactNode } from "react";
import { Button, ErrorNote, Facts, Field, Page, Skeleton, Tag, type Tone } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { ago, cn, dateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Integrations } from "@/lib/types";

const RETURN: Record<string, [string, boolean]> = {
  connected: ["Gmail is connected. The first sync is running.", true], cancelled: ["Gmail was not connected.", false],
  scope: ["Gmail was not connected. Tick the box that lets Pickup read your email, then try again.", false], failed: ["Google did not complete the sign-in. Try again.", false],
};

function Section({ title, about, tone, state, icon: Icon, children }: { title: string; about: string; tone: Tone; state: string; icon: LucideIcon; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <header className="mb-5 flex items-start gap-4">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-md border border-line text-soft"><Icon size={17} strokeWidth={1.8} /></span>
        <div className="min-w-0 flex-1"><h2 className="heading text-[14.5px]">{title}</h2><p className="text-[13px] text-mute">{about}</p></div>
        <Tag tone={tone} className="mt-1">{state}</Tag>
      </header>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

function useAction<T = void>(fn: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ predicate: (q) => q.queryKey[1] !== "me" }) });
}
const values = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); return Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>; };

function Gmail({ d, admin }: { d: Integrations["gmail"]; admin: boolean }) {
  const { workspace } = useSession();
  const connect = useMutation({ mutationFn: () => api<{ url: string }>("/integrations/gmail/connect", { method: "POST" }), onSuccess: ({ url }) => window.location.assign(url) });
  const boxes = useQuery({ queryKey: ["static", "mailboxes"], enabled: d.connected && admin, queryFn: () => api<{ items: { id: string; name: string }[] }>("/integrations/gmail/mailboxes") });
  const pick = useAction((mailbox: string) => api("/integrations/gmail/mailbox", { method: "PUT", body: { mailbox } }));
  const off = useAction(() => api("/integrations/gmail", { method: "DELETE" }));
  if (!d.connected) return (
    <>
      {workspace.is_demo ? <p className="text-soft">Real mail is never mixed into the demo workspace. Switch to your own workspace to connect Gmail.</p>
        : d.available ? <p className="text-soft">Pickup asks for read-only access. It cannot send, change or delete your email. Mail already in the mailbox is shown but not processed.</p>
        : <p className="text-soft">The server needs a Google OAuth client first. Set <code>GOOGLE_CLIENT_ID</code> and <code>GOOGLE_CLIENT_SECRET</code>, and allow this redirect address in Google Cloud: <code className="break-all">{d.redirect_uri}</code></p>}
      <Button variant="primary" disabled={!admin || !d.available || workspace.is_demo} busy={connect.isPending} onClick={() => connect.mutate()}>Connect Gmail</Button><ErrorNote error={connect.error} />
    </>
  );
  return (
    <>
      <ErrorNote error={d.error} />
      <Facts items={[["Account", d.email], ["Last sync", d.last_sync_at ? ago(d.last_sync_at) : "Running now"], ["New mail", d.push ? "Push notifications, with polling as backup" : `Checked every ${d.poll_seconds} seconds`], ...(d.push_error ? [["Push", d.push_error] as [string, string]] : [])]} />
      <Field label="Mailbox"><select value={d.mailbox ?? "INBOX"} disabled={!boxes.data || pick.isPending} onChange={(e) => pick.mutate(e.target.value)}>{boxes.data?.items.map((b) => <option key={b.id} value={b.id}>{b.name}</option>) ?? <option>{d.mailbox}</option>}</select></Field>
      <div className="flex gap-2">{d.error && <Button variant="primary" onClick={() => connect.mutate()}>Reconnect</Button>}<Button variant="danger" disabled={!admin} busy={off.isPending} onClick={() => confirm("Disconnect Gmail? Leads and stored messages stay.") && off.mutate()}>Disconnect</Button></div>
      <ErrorNote error={boxes.error ?? pick.error ?? off.error ?? connect.error} />
    </>
  );
}

const AI = { gemini: ["Gemini", "Google AI Studio", Sparkles], groq: ["Groq", "the Groq console", Zap] } as const;

function AiKey({ d, admin }: { d: Integrations["ai"][number]; admin: boolean }) {
  const [label, where] = AI[d.kind];
  const save = useAction((api_key: string) => api<{ resumed: number }>(`/integrations/ai/${d.kind}`, { method: "PUT", body: { api_key } }));
  const test = useMutation({ mutationFn: async () => { const r = await api<{ ok: boolean; error: string | null }>(`/integrations/ai/${d.kind}/test`, { method: "POST" }); if (!r.ok) throw new Error(r.error ?? "The test failed."); } });
  const off = useAction(() => api(`/integrations/${d.kind}`, { method: "DELETE" }));
  return (
    <>
      <Facts items={[["Model", d.model], ...(d.configured ? [["Key", d.source === "workspace" ? "Saved for this workspace, encrypted" : "From the server's .env file"] as [string, string]] : [])]} />
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { const form = e.currentTarget; test.reset(); save.mutate(values(e).api_key, { onSuccess: () => form.reset() }); }}>
        <div className="min-w-48 flex-1"><Field label={d.configured ? "Replace API key" : "API key"}><input name="api_key" type="password" autoComplete="off" required minLength={10} disabled={!admin} /></Field></div>
        <Button type="submit" variant={d.configured ? "secondary" : "primary"} disabled={!admin} busy={save.isPending} className="min-h-[39px]">Check and save</Button>
        {d.configured && <Button disabled={!admin} busy={test.isPending} onClick={() => test.mutate()} className="min-h-[39px]">Test</Button>}
        {d.source === "workspace" && <Button variant="danger" disabled={!admin} busy={off.isPending} onClick={() => off.mutate()} className="min-h-[39px]">Remove</Button>}
      </form>
      {test.isSuccess && <p role="status" className="text-ok">{label} accepted the key.</p>}
      <ErrorNote error={save.error ?? test.error ?? off.error} />
      <p className="text-[13px] text-mute">Create a key in {where}. Waiting enquiries continue as soon as it is saved.</p>
    </>
  );
}

const SARVAM = [["org_id", "Organisation ID"], ["workspace_id", "Workspace ID"], ["agent_id", "Agent ID"], ["agent_version", "Agent version"], ["connection_id", "Telephony connection ID"], ["phone_number", "Agent phone number"]] as const;

function Sarvam({ d, admin }: { d: Integrations["sarvam"]; admin: boolean }) {
  const save = useAction((f: Record<string, string>) => api("/integrations/sarvam", { method: "PUT", body: { ...f, api_key: f.api_key || null, agent_version: Number(f.agent_version) } }));
  const test = useAction(async () => { const r = await api<{ ok: boolean; error: string | null }>("/integrations/sarvam/test", { method: "POST" }); if (!r.ok) throw new Error(r.error ?? "The test failed."); });
  const toggle = useAction((enabled: boolean) => api("/integrations/sarvam/toggle", { method: "POST", body: { enabled } }));
  const off = useAction(() => api("/integrations/sarvam", { method: "DELETE" }));
  const fields = save.error instanceof ApiError ? save.error.fields : {};
  return (
    <>
      {!d.webhook_public && <p className="rounded-md bg-[#faefd2] px-3 py-2 text-[13px]">Sarvam cannot reach this server to report results, because BACKEND_URL is not a public https address. Results would be fetched by lookup about 10 minutes after each call.</p>}
      {d.source === "environment" && d.configured && <p className="text-soft">Configured through the server environment. Saving details here overrides it for this workspace.</p>}
      <form key={String(d.has_key)} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" onSubmit={(e) => save.mutate(values(e))}>
        <div className="sm:col-span-2 lg:col-span-3"><Field label="API key" hint={d.has_key ? "A key is saved. Leave empty to keep it." : undefined}><input name="api_key" type="password" autoComplete="off" required={!d.has_key} placeholder={d.has_key ? "••••••••••••" : ""} disabled={!admin} /></Field></div>
        {SARVAM.map(([k, label]) => <Field key={k} label={label} error={fields[k]}><input name={k} required type={k === "agent_version" ? "number" : "text"} min={1} defaultValue={d.config[k] ?? ""} disabled={!admin} /></Field>)}
        <div className="flex flex-wrap gap-2 sm:col-span-2 lg:col-span-3">
          <Button type="submit" variant={d.has_key ? "secondary" : "primary"} disabled={!admin} busy={save.isPending}>Save</Button>
          {d.configured && <Button disabled={!admin} busy={test.isPending} onClick={() => test.mutate()}>Test connection</Button>}
          {d.has_key && <Button variant={d.enabled ? "danger" : "primary"} disabled={!admin || (!d.enabled && !d.last_ok_at)} busy={toggle.isPending} onClick={() => (d.enabled || confirm("Turn calling on? Eligible customers who gave consent will be called automatically.")) && toggle.mutate(!d.enabled)}>{d.enabled ? "Turn calling off" : "Turn calling on"}</Button>}
          {d.has_key && <Button variant="ghost" disabled={!admin} busy={off.isPending} onClick={() => confirm("Remove the saved Sarvam details?") && off.mutate()}>Remove</Button>}
        </div>
      </form>
      {test.isSuccess && <p role="status" className="text-ok">The connection works. No call was placed.</p>}
      {d.last_ok_at && !test.isSuccess && <p className="text-[13px] text-mute">Last tested {dateTime(d.last_ok_at)}</p>}
      <ErrorNote error={(Object.keys(fields).length ? null : save.error) ?? test.error ?? toggle.error ?? off.error ?? d.error} />
      <p className="text-[13px] text-mute">In Sarvam, declare these agent variables so the assistant can use them: customer_name, business_name, enquiry_summary, call_brief, approved_information.</p>
    </>
  );
}

function Website({ d, admin }: { d: Integrations["website"]; admin: boolean }) {
  const [created, setCreated] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const create = useAction(async (f: Record<string, string>) => { const r = await api<{ key: string }>("/integrations/website/keys", { method: "POST", body: { name: f.name, allowed_origins: f.origins.split(/[\s,]+/).filter(Boolean) } }); setCreated(r.key); });
  const revoke = useAction((id: string) => api(`/integrations/website/keys/${id}`, { method: "DELETE" }));
  const test = useMutation({ mutationFn: async (key: string) => {
    const res = await fetch(d.endpoint, { method: "POST", headers: { "Content-Type": "application/json", "X-Form-Key": key, "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ name: "Test enquiry", email: "test@example.com", message: "Test submission from the Integrations page." }) }).catch(() => { throw new Error("The endpoint could not be reached from this browser."); });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? `The endpoint answered ${res.status}.`);
  } });
  const snippet = `const form = document.querySelector("#contact-form");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const f = Object.fromEntries(new FormData(form));
  const res = await fetch("${d.endpoint}", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Form-Key": "${created ?? "YOUR_FORM_KEY"}",
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: JSON.stringify({
      name: f.name, email: f.email, phone: f.phone, message: f.message,
      consent_to_call: f.consent === "on", // an unticked checkbox by default
    }),
  });
  if (res.ok) form.reset();
});`;
  return (
    <>
      {d.keys.length > 0 && <ul className="divide-y divide-line rounded-md border border-line">{d.keys.map((k) => (
        <li key={k.id} className="flex items-center justify-between gap-3 px-3 py-2.5"><div className="min-w-0"><p>{k.name} <span className="ml-1 font-mono text-[12px] text-mute">{k.prefix}…</span></p><p className="truncate text-[13px] text-mute">{k.allowed_origins.join(", ") || "Any website"}, {k.last_used_at ? `last used ${ago(k.last_used_at)}` : "never used"}</p></div><Button variant="danger" disabled={!admin} onClick={() => confirm(`Revoke “${k.name}”? Forms using it stop working.`) && revoke.mutate(k.id)}>Revoke</Button></li>))}</ul>}
      {created && <div className="space-y-2.5 rounded-md border border-line-strong bg-raised p-3"><p>Copy your form key now. It is not shown again.</p><code className="block break-all">{created}</code><Button busy={test.isPending} onClick={() => test.mutate(created)}>Send a test enquiry</Button>{test.isSuccess && <p role="status" className="text-ok">Received. The test lead is in your workspace.</p>}<ErrorNote error={test.error} /></div>}
      <form className="grid items-start gap-3 sm:grid-cols-2" onSubmit={(e) => { const form = e.currentTarget; test.reset(); create.mutate(values(e), { onSuccess: () => form.reset() }); }}>
        <Field label="Key name"><input name="name" required maxLength={80} placeholder="Main website" disabled={!admin} /></Field>
        <Field label="Allowed websites" optional hint="Include your site to block others from using the key."><input name="origins" placeholder="https://www.example.com" disabled={!admin} /></Field>
        <div className="sm:col-span-2"><Button type="submit" disabled={!admin} busy={create.isPending}>Create form key</Button></div>
      </form>
      <ErrorNote error={create.error ?? revoke.error} />
      <div><div className="mb-1.5 flex items-center justify-between"><p className="text-[13px] font-medium">Add this to your website</p><Button variant="ghost" onClick={() => void navigator.clipboard.writeText(snippet).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>{copied ? "Copied" : "Copy"}</Button></div><pre tabIndex={0} className="max-h-72 overflow-x-auto rounded-md border border-line bg-raised p-3.5 font-mono text-[12.5px] leading-relaxed text-soft">{snippet}</pre></div>
    </>
  );
}

function Content() {
  const { can } = useSession();
  const back = RETURN[useSearchParams().get("gmail") ?? ""];
  const { data: d, error, refetch } = useQuery({ queryKey: ["static", "integrations"], queryFn: () => api<Integrations>("/integrations") });
  const admin = can("admin");
  const ready = d?.ai.filter((a) => a.configured) ?? [];
  if (!d) return error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={10} />;
  return (
    <>
      {back && <p role="status" className={`mb-5 ${back[1] ? "text-ok" : "text-warn"}`}>{back[0]}</p>}
      {!admin && <p className="mb-5 text-warn">Only administrators can change integrations.</p>}
      <p className="mb-4 flex flex-wrap items-center gap-x-2 gap-y-1 text-soft">
        {ready.length > 1 ? <>{AI[ready[0].kind][0]} reads each enquiry first. {AI[ready[1].kind][0]} takes over if it fails.</> : ready.length ? <>{AI[ready[0].kind][0]} reads each enquiry. Add {AI[ready[0].kind === "gemini" ? "groq" : "gemini"][0]} as a backup.</> : "Add a Gemini or Groq key so Pickup can read enquiries."}
      </p>
      <div className="grid items-start gap-5 xl:grid-cols-2">
        {d.ai.map((a, i) => <Section key={a.kind} title={AI[a.kind][0]} icon={AI[a.kind][2]} about={i === 0 ? "Asked first for every enquiry." : "The backup, used when the first one fails."} tone={a.configured ? "ok" : "warn"} state={a.configured ? "Configured" : "API key needed"}><AiKey d={a} admin={admin} /></Section>)}
        <Section title="Gmail" icon={Mail} about="Turns incoming email into leads." tone={d.gmail.error ? "bad" : d.gmail.connected ? "ok" : "warn"} state={d.gmail.error ? "Needs attention" : d.gmail.connected ? "Connected" : "Not connected"}><Gmail d={d.gmail} admin={admin} /></Section>
        <Section title="Website form" icon={Globe} about="Send enquiries from your existing website." tone={d.website.keys.length ? "ok" : "mute"} state={d.website.keys.length ? `${d.website.keys.length} active ${d.website.keys.length === 1 ? "key" : "keys"}` : "No keys yet"}><Website d={d.website} admin={admin} /></Section>
        <div className="xl:col-span-2"><Section title="Sarvam voice" icon={PhoneCall} about="Places follow-up calls to customers who agreed to one." tone={d.sarvam.enabled ? "ok" : "warn"} state={d.sarvam.enabled ? "Calling is on" : d.sarvam.configured ? "Configured, calling is off" : `Missing ${d.sarvam.missing.length} settings`}><Sarvam d={d.sarvam} admin={admin} /></Section></div>
      </div>
    </>
  );
}

export default function IntegrationsPage() {
  return <Page title="Integrations"><Suspense fallback={<Skeleton rows={10} />}><Content /></Suspense></Page>;
}
