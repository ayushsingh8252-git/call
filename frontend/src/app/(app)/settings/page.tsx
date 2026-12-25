"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Avatar, Button, ErrorNote, Field, Page, Panel, Skeleton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useSession, useWorkspaceInfo } from "@/lib/session";
import type { Settings, WorkspaceInfo } from "@/lib/types";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Form({ info }: { info: WorkspaceInfo }) {
  const qc = useQueryClient();
  const admin = useSession().can("admin");
  const [s, setS] = useState<Settings>(info.settings);
  const [services, setServices] = useState(info.settings.services.join("\n"));
  const save = useMutation({ mutationFn: () => api("/workspace", { method: "PATCH", body: { name: s.business_name.trim() || undefined, settings: { ...s, services: services.split("\n").map((x) => x.trim()).filter(Boolean) } } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["static"] }) });
  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => { save.reset(); setS((c) => ({ ...c, [k]: v })); };
  const errors = save.error instanceof ApiError ? save.error.fields : {};
  const check = (k: "auto_call" | "recordings_enabled", label: string, hint: string) => <label className="flex items-start gap-2.5"><input type="checkbox" checked={s[k]} onChange={(e) => set(k, e.target.checked)} className="mt-0.5 size-4 accent-ink" /><span>{label}<span className="block text-[13px] text-mute">{hint}</span></span></label>;
  const num = (k: "max_call_attempts" | "retry_minutes" | "stale_hours" | "handover_hours", label: string, min: number, max: number, hint?: string) => <Field label={label} hint={hint} error={errors[`settings.${k}`]}><input type="number" min={min} max={max} value={s[k]} onChange={(e) => set(k, Number(e.target.value))} /></Field>;
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <fieldset disabled={!admin} className="space-y-5">
        <Panel title="Business" bodyClass="space-y-4">
          <Field label="Business name"><input value={s.business_name} maxLength={120} onChange={(e) => set("business_name", e.target.value)} /></Field>
          <Field label="What you do" hint="Helps the AI judge whether an email is relevant."><textarea rows={2} maxLength={1000} value={s.business_description} onChange={(e) => set("business_description", e.target.value)} /></Field>
          <Field label="Services" hint="One per line. Shown in the enquiry form."><textarea rows={4} value={services} onChange={(e) => { save.reset(); setServices(e.target.value); }} /></Field>
          <Field label="Approved information" hint="The only facts about your business the voice assistant is given."><textarea rows={4} maxLength={4000} value={s.approved_information} onChange={(e) => set("approved_information", e.target.value)} /></Field>
        </Panel>
        <Panel title="Calling" bodyClass="space-y-5">
          {check("auto_call", "Call eligible leads automatically", "When off, each call waits for someone to approve it.")}
          <div className="grid gap-3.5 sm:grid-cols-3"><Field label="From"><input type="time" min="09:00" max="21:00" value={s.call_start.slice(0, 5)} onChange={(e) => set("call_start", e.target.value)} /></Field><Field label="Until"><input type="time" min="09:00" max="21:00" value={s.call_end.slice(0, 5)} onChange={(e) => set("call_end", e.target.value)} /></Field><Field label="Time zone" error={errors["settings.timezone"]}><input value={s.timezone} onChange={(e) => set("timezone", e.target.value)} /></Field></div>
          <div><p className="mb-1.5 text-[13px] font-medium">Days</p><div className="flex flex-wrap gap-1.5">{DAYS.map((d, i) => { const on = s.call_days.includes(i); return <Button key={d} aria-pressed={on} variant={on ? "primary" : "secondary"} onClick={() => set("call_days", on ? s.call_days.filter((x) => x !== i) : [...s.call_days, i].sort())}>{d}</Button>; })}</div></div>
          <p className="text-[13px] text-mute">Calling hours can be narrowed but never extended beyond 9 am to 9 pm.</p>
          <div className="grid gap-3.5 sm:grid-cols-3">{num("max_call_attempts", "Attempts per lead", 1, 3)}{num("retry_minutes", "Minutes between attempts", 30, 1440)}{num("stale_hours", "Ask before calling after (hours)", 1, 168)}</div>
          {check("recordings_enabled", "Allow playing call recordings", "The assistant then says that the call may be recorded.")}
        </Panel>
        <Panel title="Handover"><div className="max-w-56">{num("handover_hours", "Respond within (hours)", 1, 72)}</div></Panel>
      </fieldset>
      <div className="sticky bottom-0 mt-4 flex items-center gap-3 border-t border-line bg-canvas py-4"><Button type="submit" variant="primary" disabled={!admin} busy={save.isPending}>Save settings</Button>{save.isSuccess && <span role="status" className="text-ok">Saved</span>}<ErrorNote error={save.error} /></div>
    </form>
  );
}

function People({ info }: { info: WorkspaceInfo }) {
  const qc = useQueryClient();
  const { me, can } = useSession();
  const admin = can("admin");
  const add = useMutation({ mutationFn: (body: object) => api("/workspace/members", { method: "POST", body }), onSuccess: () => qc.invalidateQueries({ queryKey: ["static", "workspace"] }) });
  const rename = useMutation({ mutationFn: (full_name: string) => api("/me", { method: "PATCH", body: { full_name } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["static"] }) });
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); const form = e.currentTarget; add.mutate(Object.fromEntries(new FormData(form)), { onSuccess: () => form.reset() }); };
  return (
    <Panel title="Your team" bodyClass="p-0">
      <form key={me.full_name} onSubmit={(e) => { e.preventDefault(); rename.mutate(String(new FormData(e.currentTarget).get("full_name"))); }} className="flex items-end gap-2 px-4 py-4"><div className="flex-1"><Field label="Your name" hint="Shown on work you take over."><input name="full_name" required maxLength={120} defaultValue={me.full_name} /></Field></div><Button type="submit" busy={rename.isPending} className="mb-6 min-h-[39px]">Rename</Button></form><ErrorNote error={rename.error} className="mx-5 mb-4" />
      <ul className="divide-y divide-line border-t border-line">{info.members.map((m) => <li key={m.id} className="flex items-center gap-3 px-4 py-3"><Avatar name={m.name} /><div className="min-w-0"><p className="truncate font-medium">{m.name}{m.id === me.id && " (you)"}</p>{m.id !== me.id && <p className="truncate text-[13px] text-mute">{m.email}</p>}</div></li>)}</ul>
      {admin && <form onSubmit={submit} className="space-y-3.5 border-t border-line p-4"><p className="text-mute">Add people so you can assign leads to them.</p><Field label="Name"><input name="full_name" required /></Field><Field label="Email"><input name="email" type="email" required /></Field><Button type="submit" busy={add.isPending}>Add person</Button><ErrorNote error={add.error} /></form>}
    </Panel>
  );
}

export default function SettingsPage() {
  const { data, error, refetch } = useWorkspaceInfo();
  return <Page title="Settings">{data ? <div className="grid items-start gap-5 lg:grid-cols-[1.7fr_1fr]"><Form key={data.id} info={data} /><People info={data} /></div> : error ? <ErrorNote error={error} retry={() => refetch()} /> : <Skeleton rows={10} />}</Page>;
}
