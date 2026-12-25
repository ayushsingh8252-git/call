"use client";

import { ArrowRight, Check, GitMerge, Mail, PanelsTopLeft } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { cn } from "@/lib/format";
import { Avatar, TemperatureBadge } from "../ui";

const card = "rounded-lg bg-surface text-[15px] shadow-[0_0_0_1px_rgb(23_24_28/0.07),0_12px_28px_-14px_rgb(23_24_28/0.22)]";

const STEPS: { id: string; name: string; lead: string; rest: string; view: ReactNode }[] = [
  { id: "collect", name: "Collect", lead: "One lead, wherever they write.", rest: "Your website form and Gmail feed the same list. If someone fills in the form and then emails, both messages land on one record.",
    view: <div className="mx-auto grid w-full max-w-lg gap-3">
      <p className={cn(card, "mr-10 flex items-center gap-3 p-4")}><PanelsTopLeft size={15} className="shrink-0 text-mute" aria-hidden /><span className="flex-1">Do you have any 2BHKs?</span><span className="text-[12px] text-mute">10:42</span></p>
      <p className={cn(card, "ml-10 flex items-center gap-3 p-4")}><Mail size={15} className="shrink-0 text-mute" aria-hidden /><span className="flex-1">Hi, it&apos;s Rahul again…</span><span className="text-[12px] text-mute">11:36</span></p>
      <GitMerge size={16} className="mx-auto rotate-180 text-mute" aria-hidden />
      <p className={cn(card, "flex items-center gap-3 p-4")}><Avatar name="Rahul Sharma" /><span className="flex-1 font-medium">Rahul Sharma</span><span className="text-mute">2 messages</span></p></div> },
  { id: "rank", name: "Rank", lead: "Know who to ring first.", rest: "Each lead is hot, warm or cold, with the reason next to it. When the AI is unsure it says so and passes the lead to a person.",
    view: <div className={cn(card, "mx-auto w-full max-w-xl divide-y divide-line")}>{([["Neha Joshi", "HOT", "Clear need, budget and a date"], ["Karan Shah", "WARM", "Interested, no budget yet"], ["Meera Iyer", "COLD", "Only browsing"], ["Dev Malhotra", "NEEDS_REVIEW", "A complaint"]] as const).map(([n, t, why]) => <div key={n} className="flex items-center gap-3 px-5 py-4"><Avatar name={n} /><p className="min-w-0 flex-1 truncate"><span className="font-medium">{n}</span><span className="ml-2 text-mute max-sm:block max-sm:ml-0">{why}</span></p><TemperatureBadge value={t} /></div>)}</div> },
  { id: "call", name: "Call", lead: "It checks before it dials.", rest: "Every condition must pass or the phone does not ring. The assistant says it is an AI in its first sentence.",
    view: <div className={cn(card, "mx-auto w-full max-w-lg p-1.5")}>{["Agreed to a call, on this number", "Not on your opt-out list", "Not called in the last 24 hours", "Inside your calling hours"].map((t) => <p key={t} className="flex items-center gap-3 px-3 py-2.5"><Check size={15} strokeWidth={2.4} className="text-ok" aria-hidden />{t}</p>)}<p className="mt-1.5 rounded-md bg-ink px-3 py-2.5 text-center font-medium text-white">Calling Rahul Sharma</p></div> },
  { id: "handover", name: "Hand over", lead: "Your team starts halfway through.", rest: "Whoever picks it up gets the transcript, a summary and the next thing to do, so nobody asks the customer to repeat themselves.",
    view: <div className={cn(card, "mx-auto w-full max-w-lg p-5")}><div className="flex items-center gap-3"><Avatar name="Rahul Sharma" /><p className="flex-1 font-medium">Rahul Sharma</p><TemperatureBadge value="HOT" /></div><p className="mt-3 text-soft">Wants to move within three months. Would like to visit this weekend.</p><p className="mt-3 flex items-center gap-2 rounded-md bg-hover px-3 py-2 font-medium"><ArrowRight size={14} aria-hidden />Arrange a site visit</p><div className="mt-3 flex gap-2"><span className="rounded-md bg-ink px-3 py-1.5 text-[13px] font-medium text-white">Take over</span><span className="rounded-md border border-line-strong px-3 py-1.5 text-[13px] font-medium">Mark resolved</span></div></div> },
];

/** The list on the left follows whichever step is on screen. */
export function Steps() {
  const [on, setOn] = useState("collect");
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const seen = new IntersectionObserver((all) => { for (const e of all) if (e.isIntersecting) setOn(e.target.id); }, { rootMargin: "-45% 0px -50% 0px" });
    for (const s of STEPS) { const el = document.getElementById(s.id); if (el) seen.observe(el); }
    return () => seen.disconnect();
  }, []);
  return (
    <section id="how" aria-labelledby="how-title" className="scroll-mt-14 border-b border-line">
      <div className="frame">
        <h2 id="how-title" className="display max-w-2xl px-5 pb-14 pt-20 text-[clamp(32px,3.8vw,48px)] sm:px-10 lg:pt-28">From first message to your team</h2>
        <div className="grid border-t border-line lg:grid-cols-[200px_minmax(0,1fr)]">
          <nav aria-label="Steps" className="hidden border-r border-line lg:block"><ul className="sticky top-14 py-10">{STEPS.map((s) => <li key={s.id}><a href={`#${s.id}`} aria-current={on === s.id ? "step" : undefined} className={cn("block border-l-2 border-transparent py-1.5 pl-[38px] text-[15px] font-medium text-mute transition-colors hover:text-fg", on === s.id && "border-ink text-fg")}>{s.name}</a></li>)}</ul></nav>
          <div className="min-w-0 divide-y divide-line">
            {STEPS.map((s) => (
              <article key={s.id} id={s.id} className="grid scroll-mt-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
                <h3 className="px-5 py-10 text-[clamp(20px,1.8vw,24px)] font-medium leading-snug tracking-[-0.018em] text-mute sm:px-10 lg:py-14"><span className="text-fg">{s.lead}</span> {s.rest}</h3>
                <div className="grid items-center border-t border-line bg-raised px-5 py-12 sm:px-10 lg:min-h-[400px] lg:border-l lg:border-t-0">{s.view}</div>
              </article>))}
          </div>
        </div>
      </div>
    </section>
  );
}
