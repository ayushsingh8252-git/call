"use client";

import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cn, words } from "@/lib/format";
import type { Temperature } from "@/lib/types";
import { Spinner, TemperatureBadge } from "../ui";
import { marked } from "./marked";

type Reading = {
  details: Record<string, string | null>; category: string; reason: string; provider: string; latency_ms: number;
  analysis: null | { temperature: Temperature; action: string; confidence: number; summary: string; missing_information: string[]; call_brief: string; notes: string[] };
};
const SAMPLES: [string, string][] = [
  ["Ready to buy", "Hi, I'm Neha Joshi. We need a 3BHK in Alkapuri for around ₹80 lakh and want to move before March. Can someone call me this week?"],
  ["Just looking", "Hello, do you do kitchens? Just browsing for ideas at the moment, no rush."],
  ["Complaint", "This is the third time I am writing. The AC you installed last week is leaking and nobody has called me back."],
  ["Spam", "Boost your Google ranking! 50% off SEO services this month only. Reply STOP to unsubscribe."],
];
const NEXT: Record<string, string> = { CALL_IF_ELIGIBLE: "Call, if they agreed to one", HUMAN_REVIEW: "Pass to a person", SEND_INFORMATION: "Send information, no call", NO_ACTION: "Nothing to do" };
const PROVIDER: Record<string, string> = { gemini: "Gemini", groq: "Groq" };
const FIELDS = ["name", "service", "location", "budget", "timeline"];

export function TryIt() {
  const [text, setText] = useState(SAMPLES[0][1]);
  const read = useMutation({ mutationFn: (message: string) => api<Reading>("/playground", { method: "POST", body: { message } }) });
  const [slow, setSlow] = useState(false);
  useEffect(() => { setSlow(false); if (!read.isPending) return; const t = setTimeout(() => setSlow(true), 2400); return () => clearTimeout(t); }, [read.isPending]);
  const r = read.data, a = r?.analysis;
  const rows: [string, React.ReactNode][] = [
    ["Ready to buy?", a ? <span className="flex items-center gap-2"><TemperatureBadge value={a.temperature} /><span className="text-mute">{Math.round(a.confidence * 100)}% sure</span></span> : r ? "Not a customer" : null],
    ...FIELDS.map((k): [string, React.ReactNode] => [words(k), r ? r.details[k] ?? <span className="text-mute">Not given</span> : null]),
    ["Still to ask", a ? a.missing_information.slice(0, 3).join(", ") || "Nothing" : r ? "Nothing" : null],
    ["Next step", a ? NEXT[a.action] ?? words(a.action) : r ? "Set aside. It never becomes a lead" : null],
  ];
  return (
    <section id="try" aria-labelledby="try-title" className="scroll-mt-14 border-b border-line">
      <div className="frame">
        <div className="grid gap-4 px-5 pb-12 pt-20 sm:px-10 lg:grid-cols-2 lg:pt-28">
          <h2 id="try-title" className="display text-[clamp(32px,3.8vw,48px)]">Try it on a real message</h2>
          <p className="max-w-md self-end text-[16px] leading-relaxed text-soft">This box runs the same AI and rules that read your enquiries. Paste one you received this week and see what comes back.</p>
        </div>
        <div className="grid border-t border-line lg:grid-cols-2">
          <form onSubmit={(e) => { e.preventDefault(); read.mutate(text.trim()); }} className="flex flex-col border-line p-5 max-lg:border-b sm:p-10 lg:border-r">
            <div role="group" aria-label="Sample messages" className="-ml-2.5 flex flex-wrap gap-0.5">
              {SAMPLES.map(([label, body]) => <button key={label} type="button" aria-pressed={text === body} onClick={() => { setText(body); read.reset(); }} className={cn("rounded-md px-2.5 py-1.5 text-[13.5px] font-medium text-mute transition-colors hover:text-fg", text === body && "bg-hover text-fg")}>{label}</button>)}
            </div>
            <label htmlFor="try-text" className="sr-only">Customer message</label>
            {r ? <button type="button" onClick={() => read.reset()} title="Edit the message" className="mt-6 min-h-[220px] flex-1 cursor-text whitespace-pre-wrap text-left align-top text-[clamp(19px,1.7vw,22px)] leading-[1.55] tracking-[-0.012em]"><span className="block h-full">{marked(text, r.details)}</span></button>
              : <textarea id="try-text" value={text} minLength={10} maxLength={1500} required onChange={(e) => { setText(e.target.value); if (read.error) read.reset(); }} className="mt-6 min-h-[220px] flex-1 resize-none bg-transparent text-[clamp(19px,1.7vw,22px)] leading-[1.55] tracking-[-0.012em] outline-none" />}
            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-3">
              <button type="submit" disabled={read.isPending || text.trim().length < 10} className="flex min-h-10 items-center gap-2 rounded-md bg-ink px-4 text-[14px] font-medium text-white transition-colors hover:bg-ink-2 disabled:opacity-60">{read.isPending && <Spinner />}{read.isPending ? "Reading" : "Read this message"}</button>
              <p className="text-[13px] text-mute">Sent to Gemini or Groq. Pickup does not save it.</p>
            </div>
          </form>
          <div aria-live="polite" className="flex flex-col bg-raised p-5 sm:p-10">
            {read.error ? <p role="alert" className="m-auto max-w-sm py-10 text-center text-soft">{read.error.message}</p> : <>
              <dl className={cn("transition-opacity", read.isPending && "animate-pulse")}>
                {rows.map(([k, v], i) => <div key={k} className="grid min-h-11 grid-cols-[112px_1fr] items-center gap-3 border-b border-line py-2 text-[14px]"><dt className="text-mute">{k}</dt><dd>{v === null ? <span aria-hidden className="block h-2 rounded-full bg-line" style={{ width: `${[34, 42, 30, 38, 26, 34, 62, 50][i]}%` }} /> : <span className="block animate-[rise_.35s_ease-out_backwards]" style={{ animationDelay: `${i * 0.05}s` }}>{v}</span>}</dd></div>)}
              </dl>
              <p className="mt-auto pt-6 text-[13px] text-mute">{read.isPending ? (slow ? "Deciding how ready they are…" : "Picking out the facts…") : r ? `${a?.notes.length ? `${a.notes.join(". ")}. ` : ""}Read by ${PROVIDER[r.provider] ?? r.provider} in ${(r.latency_ms / 1000).toFixed(1)} seconds` : "The answer fills in here."}</p>
            </>}
          </div>
        </div>
      </div>
    </section>
  );
}
