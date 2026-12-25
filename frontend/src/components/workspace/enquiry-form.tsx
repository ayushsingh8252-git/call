"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Check, WandSparkles } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Button, ErrorNote, Field, Skeleton } from "../ui";

const CARD = "flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-card";

const EMPTY = { name: "", phone: "", email: "", service: "", budget: "", location: "", preferred_contact_time: "", message: "" };
type Values = typeof EMPTY;
type Config = { business_name: string; services: string[]; consent_wording: string; demo: Partial<Values> | null };
export type Receipt = { lead_id: string; lead: string; run_id: string; new_lead: boolean };

/** Fast feedback only. The backend repeats every check and has the final say. */
export function validate(v: Values, consent: boolean): Record<string, string> {
  const e: Record<string, string> = {};
  if (v.name.trim().length < 2) e.name = "Enter your name";
  if (v.phone && v.phone.replace(/\D/g, "").length < 10) e.phone = "Enter a valid phone number";
  if (v.email && !/^\S+@\S+\.\S+$/.test(v.email.trim())) e.email = "Enter a valid email address";
  if (!v.phone.trim() && !v.email.trim()) e.phone = "Enter a phone number or an email address";
  if (consent && !v.phone.trim()) e.phone = "Add a phone number to get a call";
  if (v.message.trim().length < 5) e.message = "Tell us what you are looking for";
  return e;
}

export function EnquiryForm({ onSubmitted }: { onSubmitted: (r: Receipt) => void }) {
  const { can } = useSession();
  const qc = useQueryClient();
  const config = useQuery({ queryKey: ["static", "form"], queryFn: () => api<Config>("/enquiries/form") });
  const [values, setValues] = useState<Values>(EMPTY);
  const [consent, setConsent] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  // Kept across retries, so a repeated click or a lost response cannot create two enquiries.
  const key = useRef<string | null>(null);

  const bind = (name: keyof Values) => ({
    name, value: values[name],
    onChange: (e: { target: { value: string } }) => { setValues((v) => ({ ...v, [name]: e.target.value })); setErrors(({ [name]: _, ...rest }) => rest); },
  });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const found = validate(values, consent);
    setErrors(found);
    setFailure(null);
    const first = Object.keys(found)[0];
    if (first) return void (form.elements.namedItem(first) as HTMLElement | null)?.focus();
    setBusy(true);
    key.current ??= crypto.randomUUID();
    try {
      const r = await api<Receipt>("/enquiries", { method: "POST", body: { ...values, consent_to_call: consent }, headers: { "Idempotency-Key": key.current } });
      key.current = null;
      setReceipt(r);
      onSubmitted(r);
      void qc.invalidateQueries({ queryKey: ["runs"] });
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) { key.current = null; setErrors(e.fields); }
      setFailure(e);
    } finally {
      setBusy(false);
    }
  }

  if (!config.data) return <div className={CARD}>{config.error ? <ErrorNote error={config.error} retry={() => config.refetch()} className="m-4" /> : <Skeleton rows={7} />}</div>;
  const { business_name, services, consent_wording, demo } = config.data;

  return (
    <section aria-labelledby="form-title" className={cn(CARD, "xl:min-h-0")}>
      <div className="flex min-h-11 shrink-0 items-center border-b border-line px-4 text-[14px]"><span className="heading">Website form</span></div>
      <div className="flex min-h-0 flex-1 flex-col xl:overflow-y-auto">
      <header className="flex items-start justify-between gap-3 px-4 pb-4 pt-4">
        <div>
          <p className="text-[13px] text-mute">{business_name}</p>
          <h2 id="form-title" className="heading text-[18px]">Send us an enquiry</h2>
        </div>
        {demo && !receipt && (
          <Button variant="secondary" onClick={() => { setValues({ ...EMPTY, ...demo }); setConsent(true); setErrors({}); }}><WandSparkles size={14} />Fill demo details</Button>
        )}
      </header>
      {receipt ? (
        <motion.div role="status" initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="flex flex-1 flex-col items-start gap-4 px-4 pb-8 pt-2">
          <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ duration: 0.2 }} className="grid size-9 place-items-center rounded-full bg-ok text-white"><Check size={18} strokeWidth={2.6} /></motion.span>
          <div>
            <p className="heading text-[18px]">Thank you, {values.name.trim().split(" ")[0]}</p>
            <p className="mt-1 text-mute">{receipt.new_lead ? <>Your enquiry was saved as <b className="font-medium text-fg">{receipt.lead}</b>.</> : <>Your enquiry was added to <b className="font-medium text-fg">{receipt.lead}</b>, which already had these contact details.</>}</p>
          </div>
          <Button onClick={() => { setReceipt(null); setValues(EMPTY); setConsent(false); }}>Send another enquiry</Button>
        </motion.div>
      ) : (
        <form onSubmit={submit} noValidate className="flex flex-1 flex-col gap-3.5 px-4 pb-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Full name" error={errors.name}><input autoComplete="name" {...bind("name")} /></Field>
            <Field label="Phone" error={errors.phone}><input type="tel" autoComplete="tel" placeholder="+91" {...bind("phone")} /></Field>
            <Field label="Email" error={errors.email}><input type="email" autoComplete="email" {...bind("email")} /></Field>
            <Field label="Interested in" error={errors.service}>
              {services.length ? <select {...bind("service")}><option value="">Choose a service</option>{services.map((s) => <option key={s}>{s}</option>)}</select> : <input {...bind("service")} />}
            </Field>
            <Field label="Budget" optional error={errors.budget}><input {...bind("budget")} /></Field>
            <Field label="Location" optional error={errors.location}><input {...bind("location")} /></Field>
          </div>
          <Field label="Message" error={errors.message}><textarea rows={3} {...bind("message")} /></Field>
          <Field label="Best time to contact you" optional error={errors.preferred_contact_time}><input placeholder="Weekdays after 11 am" {...bind("preferred_contact_time")} /></Field>
          <label className="flex items-start gap-2.5 text-[12.5px] leading-snug text-mute">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-ink" />{consent_wording}
          </label>
          {failure !== null && <p role="alert" className="rounded-md border border-bad/30 bg-[#fdeeea] px-3 py-2 text-[#8c1f0f]">{(failure as Error).message}</p>}
          <Button type="submit" variant="primary" busy={busy} disabled={!can("agent")} className="mt-auto min-h-9 w-full">{busy ? "Sending" : "Submit enquiry"}</Button>
          {!can("agent") && <p className="text-[12px] text-mute">Your role can view this workspace but not submit enquiries.</p>}
        </form>
      )}
      </div>
    </section>
  );
}
