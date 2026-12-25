"use client";

import { useReducedMotion } from "framer-motion";
import { ArrowRight, Check, Mail, PanelsTopLeft, Pause, Phone, PhoneOff, Play, Volume2, VolumeX, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/format";
import type { Temperature } from "@/lib/types";
import { Avatar, TemperatureBadge } from "../ui";
import { marked } from "./marked";

type Line = ["agent" | "customer", string];
type Lead = {
  name: string; time: string; source: "Website" | "Email"; message: string; facts: Record<string, string>;
  verdict: Temperature; why: string; checks: [string, boolean][]; call: Line[]; next: string; stopped?: boolean;
};

/** Written examples. The assistant's first line is the one the product really uses. */
const LEADS: Lead[] = [
  { name: "Rahul Sharma", time: "10:42", source: "Website", message: "Hi, looking for a 2BHK in Vadodara, budget around ₹45 lakh. Want to move within three months.",
    facts: { Service: "2BHK", Location: "Vadodara", Budget: "around ₹45 lakh", Timeline: "within three months" },
    verdict: "HOT", why: "Clear need, budget and a date.", checks: [["Agreed to a call", true], ["Not opted out", true], ["Within calling hours", true]],
    call: [["agent", "Hello Rahul, I am an AI assistant calling from UrbanNest Properties about the enquiry you sent us. Is this a good time to talk?"], ["customer", "Yes, go ahead. That was quick."], ["agent", "You asked about a two bedroom flat in Vadodara. Would you like to see one?"], ["customer", "This weekend, if possible."], ["agent", "I will pass that to our sales team, and they will confirm a time."]],
    next: "Arrange a site visit this weekend" },
  { name: "Priya Patel", time: "10:39", source: "Email", message: "My son chipped a tooth yesterday. Do you see children, and can we come in this week?",
    facts: { Service: "chipped a tooth", Timeline: "this week" },
    verdict: "HOT", why: "Needs an appointment soon.", checks: [["Agreed to a call", false]], call: [], next: "Reply by email and offer a time" },
  { name: "Arjun Rao", time: "10:31", source: "Website", message: "Send me details of the evening batch for class 12 physics.",
    facts: { Service: "class 12 physics", Timeline: "evening batch" },
    verdict: "WARM", why: "Interested, no budget yet.", checks: [["Agreed to a call", true], ["Not opted out", true], ["Within calling hours", true]],
    call: [["agent", "Hello Arjun, I am an AI assistant calling from BrightPath Coaching about the enquiry you sent us. Is this a good time to talk?"], ["customer", "No. Please don't call me again."], ["agent", "Understood. I am sorry to have disturbed you. Goodbye."]],
    next: "Number blocked. It will not be called again", stopped: true },
  { name: "Dev Malhotra", time: "10:18", source: "Email", message: "Third time writing. The AC you installed last week is leaking and nobody has called me back.",
    facts: { Service: "AC", Timeline: "last week" },
    verdict: "NEEDS_REVIEW", why: "A complaint always goes to a person.", checks: [["Suitable for an AI call", false]], call: [], next: "Someone from your team should ring Dev today" },
];

const READ = 1, JUDGE = 2, CHECK = 3, RING = 4, TALK = 5;
const spoken = (text: string) => Math.max(1500, text.length * 46);

export function ProductDemo() {
  const still = useReducedMotion();
  const [pick, setPick] = useState(0);
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [sound, setSound] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const lead = LEADS[pick];
  const calls = lead.call.length > 0;
  const end = calls ? TALK + lead.call.length : RING;
  const over = at >= end;
  const line = calls && at >= TALK && !over ? lead.call[at - TALK] : null;
  const log = useRef<HTMLOListElement>(null);
  const text = useMemo(() => marked(lead.message, at >= READ ? lead.facts : {}), [lead, at >= READ]); // eslint-disable-line react-hooks/exhaustive-deps

  const open = (i: number) => { setPick(i); setAt(0); setSeconds(0); setPlaying(true); };
  // Someone who prefers no motion sees the finished lead.
  useEffect(() => { if (still) { setAt(end); setPlaying(false); } }, [still, end]);

  useEffect(() => {
    if (!playing) return;
    if (over) { if (sound) return; const t = setTimeout(() => open((pick + 1) % LEADS.length), 5500); return () => clearTimeout(t); }
    const next = () => setAt((n) => n + 1);
    if (line && sound && "speechSynthesis" in window) {
      const synth = window.speechSynthesis;
      const english = synth.getVoices().filter((v) => v.lang.startsWith("en"));
      const local = english.filter((v) => v.lang.startsWith("en-IN"));
      const voices = local.length > 1 ? local : english;
      const say = new SpeechSynthesisUtterance(line[1]);
      say.lang = "en-IN";
      say.voice = voices[line[0] === "agent" ? 0 : Math.min(1, voices.length - 1)] ?? null;
      say.pitch = line[0] === "agent" ? 1.05 : 0.85;
      let gone = false;
      const done = () => { if (!gone) { gone = true; next(); } };
      say.onend = done;
      say.onerror = done;
      const guard = setTimeout(done, spoken(line[1]) * 3); // some browsers never report the end
      synth.speak(say);
      return () => { gone = true; clearTimeout(guard); synth.cancel(); };
    }
    const t = setTimeout(next, line ? spoken(line[1]) : [900, 1500, 1200, 1300, 1900][at]);
    return () => clearTimeout(t);
  }, [at, line, over, pick, playing, sound]);
  useEffect(() => {
    if (!playing || !line) return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [playing, line]);
  useEffect(() => { log.current?.scrollTo?.({ top: log.current.scrollHeight, behavior: "smooth" }); }, [at]);

  const status = !calls ? (at > CHECK ? "No call" : "Waiting") : over ? "Call ended" : at >= TALK ? "On the call" : at === RING ? "Ringing" : "Waiting";
  const row = "grid min-h-9 grid-cols-[96px_1fr] items-center border-b border-line text-[13px]";
  return (
    <section aria-label="Example of Pickup at work" className="overflow-hidden rounded-[14px] bg-surface text-left shadow-[0_0_0_1px_rgb(23_24_28/0.08),0_40px_80px_-24px_rgb(23_24_28/0.45)]">
      <div className="grid lg:h-[492px] lg:grid-cols-[224px_minmax(0,1fr)_340px]">
        <div className="min-w-0 border-line bg-raised max-lg:border-b lg:border-r">
          <div className="hidden h-11 items-center justify-between border-b border-line px-4 lg:flex"><p className="heading text-[13.5px]">Leads</p><p className="text-[12.5px] text-mute">Today</p></div>
          <ul className="flex gap-1 overflow-x-auto p-2 lg:block lg:space-y-0.5">
            {LEADS.map((l, i) => (
              <li key={l.name} className="shrink-0">
                <button type="button" aria-pressed={i === pick} onClick={() => open(i)} className={cn("flex w-full items-center gap-2.5 rounded-md px-2 py-2 text-left transition-colors hover:bg-hover", i === pick && "bg-surface shadow-[0_0_0_1px_var(--color-line-strong)] hover:bg-surface")}>
                  <Avatar name={l.name} /><span className="min-w-0"><span className="block truncate text-[13px] font-medium">{l.name}</span><span className="flex items-center gap-1 text-[12px] text-mute">{l.source === "Email" ? <Mail size={11} aria-hidden /> : <PanelsTopLeft size={11} aria-hidden />}{l.source}, {l.time}</span></span>
                </button>
              </li>))}
          </ul>
        </div>

        <div className="flex min-w-0 flex-col max-lg:min-h-[520px]">
          <div className="flex h-11 items-center gap-2 border-b border-line px-5"><p className="heading text-[13.5px]">{lead.name}</p>{at >= JUDGE && <span key={pick} className="animate-[rise_.3s_ease-out]"><TemperatureBadge value={lead.verdict} /></span>}</div>
          <div className="flex-1 space-y-5 p-5">
            <p className="min-h-[3.2em] text-[15.5px] leading-[1.65]">“{text}”</p>
            <dl>
              {["Service", "Location", "Budget", "Timeline"].map((k, i) => (
                <div key={k} className={row}><dt className="text-mute">{k}</dt><dd>{at >= READ && (lead.facts[k] ? <span key={`${pick}${k}`} className="inline-block animate-[rise_.35s_ease-out_backwards]" style={{ animationDelay: `${0.25 + i * 0.16}s` }}>{lead.facts[k]}</span> : <span className="text-mute">Not given</span>)}</dd></div>))}
              <div className={row}><dt className="text-mute">Why</dt><dd>{at >= JUDGE && <span key={pick} className="inline-block animate-[rise_.35s_ease-out]">{lead.why}</span>}</dd></div>
            </dl>
            <ul className="flex min-h-6 flex-wrap gap-x-5 gap-y-1.5 text-[13px]">
              {at >= CHECK && lead.checks.map(([t, ok], i) => <li key={`${pick}${t}`} className="flex animate-[rise_.3s_ease-out_backwards] items-center gap-1.5" style={{ animationDelay: `${i * 0.25}s` }}>{ok ? <Check size={14} strokeWidth={2.6} className="text-ok" aria-label="Passed" /> : <X size={14} strokeWidth={2.6} className="text-bad" aria-label="Not passed" />}{t}</li>)}
            </ul>
          </div>
          <div className="min-h-[60px] border-t border-line px-5 py-3">
            {over ? <p key={pick} className="flex min-h-9 animate-[rise_.35s_ease-out] items-center gap-2 text-[14px] font-medium">{lead.stopped ? <PhoneOff size={15} className="shrink-0 text-bad" aria-hidden /> : <ArrowRight size={15} className="shrink-0" aria-hidden />}{lead.next}</p> : <p className="flex min-h-9 items-center text-[13px] text-mute">{["New enquiry", "Reading the message", "Judging how ready they are", "Checking the calling rules", "Calling", "Talking to the customer"][Math.min(at, TALK)]}</p>}
          </div>
        </div>

        <div className="flex min-w-0 flex-col border-line max-lg:border-t lg:border-l">
          <div className="flex h-11 items-center gap-2 border-b border-line px-4 text-[13px]">
            <span className="relative grid size-4 place-items-center">{at === RING && calls && playing && <span aria-hidden className="absolute inset-0 animate-[ring-out_1.1s_ease-out_infinite] rounded-full bg-ink" />}<Phone size={14} aria-hidden /></span>
            <span className="font-medium">{status}</span><span className="ml-auto font-mono text-[12.5px] text-mute">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}</span>
          </div>
          <ol ref={log} tabIndex={0} aria-label="Transcript" className="h-[330px] space-y-4 overflow-y-auto p-4 lg:h-auto lg:flex-1">
            {calls ? lead.call.slice(0, Math.max(0, at - TALK + 1)).map(([who, words], i) => (
              <li key={`${pick}-${i}`} className="text-[13.5px] leading-[1.55]"><p className="mb-0.5 text-[12px] text-mute">{who === "agent" ? "Assistant" : lead.name.split(" ")[0]}</p><p className={who === "agent" ? "text-soft" : "text-fg"}>{words.split(" ").map((w, n) => <span key={n} style={i === at - TALK && !still ? { animation: `word-in .2s linear ${n * 0.07}s backwards` } : undefined}>{w} </span>)}</p></li>))
              : at > CHECK && <li className="animate-[rise_.3s_ease-out] text-[13.5px] text-mute">Pickup did not call {lead.name.split(" ")[0]}. {lead.verdict === "NEEDS_REVIEW" ? "This one needs a person." : "They never agreed to a call."}</li>}
          </ol>
          <div className="flex h-[60px] items-center gap-3 border-t border-line px-4">
            <button type="button" aria-label={playing ? "Pause the example" : "Play the example"} onClick={() => (over && !playing ? open(pick) : setPlaying(!playing))} className="grid size-8 shrink-0 place-items-center rounded-md border border-line-strong transition-colors hover:bg-hover">{playing ? <Pause size={14} /> : <Play size={14} />}</button>
            <div aria-hidden className="flex h-6 min-w-0 flex-1 items-center gap-[3px] overflow-hidden">{Array.from({ length: 34 }, (_, i) => <span key={i} className={cn("h-full w-[2px] shrink-0 rounded-full transition-colors", line ? "bg-ink" : "scale-y-[0.12] bg-line-strong")} style={line && playing ? { maxHeight: `${35 + 65 * Math.abs(Math.sin(i * 1.7))}%`, animation: `voice ${0.5 + ((i * 7) % 5) * 0.13}s ease-in-out ${-(i * 0.09) % 1}s infinite` } : { transform: "scaleY(.14)" }} />)}</div>
            <button type="button" aria-pressed={sound} onClick={() => { setSound(!sound); if (!sound) open(calls ? pick : 0); }} title="Read aloud by your browser's own voice" className="flex min-h-8 shrink-0 items-center gap-1.5 rounded-md px-2 text-[13px] font-medium hover:bg-hover">{sound ? <Volume2 size={15} /> : <VolumeX size={15} />}{sound ? "Sound on" : "Listen"}</button>
          </div>
        </div>
      </div>
    </section>
  );
}
