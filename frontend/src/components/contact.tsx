"use client";

import { Check, Copy, Mail, Phone } from "lucide-react";
import { useState } from "react";
import { Button, buttonClass } from "./ui";

/** Every way to reach a customer. A desktop often cannot dial, so the number can be copied too. */
export function Contact({ phone, email }: { phone: string | null; email: string | null }) {
  const [copied, setCopied] = useState(false);
  if (!phone && !email) return <p className="text-[13px] text-mute">No phone number or email yet.</p>;
  const copy = async () => { await navigator.clipboard.writeText(phone!); setCopied(true); setTimeout(() => setCopied(false), 1600); };
  return (
    <div className="flex flex-wrap gap-2">
      {phone && <span className="inline-flex"><a href={`tel:${phone}`} className={buttonClass("secondary", "rounded-r-none tabular-nums")}><Phone size={14} aria-hidden /><span className="sr-only">Call</span>{phone}</a><Button onClick={copy} aria-label={copied ? "Number copied" : "Copy number"} title="Copy number" className="-ml-px rounded-l-none px-2">{copied ? <Check size={14} className="text-ok" /> : <Copy size={14} />}</Button></span>}
      {email && <a href={`mailto:${email}`} className={buttonClass("secondary", "min-w-0 max-w-full")}><Mail size={14} aria-hidden className="shrink-0" /><span className="sr-only">Email</span><span className="truncate">{email}</span></a>}
    </div>
  );
}
