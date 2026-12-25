"use client";

import { motion } from "framer-motion";
import Link from "next/link";
import { useState } from "react";
import { cn } from "@/lib/format";
import type { Slot, Temperature } from "@/lib/types";
import { TEMPERATURE } from "./ui";

const dayName = (at: string, long = false) => new Date(at).toLocaleDateString("en-GB", long ? { weekday: "short", day: "numeric", month: "short" } : { day: "numeric", month: "short" });
const hourName = (at: string) => new Date(at).toLocaleTimeString("en-IN", { hour: "numeric", hour12: true });
const SOURCES = [["email", "Email", "bg-[#9a9da6]"], ["website", "Website", "bg-ink"]] as const;

/** Enquiries over time, stacked by where they came from. A day opens the leads behind it. */
export function DailyChart({ slots, unit }: { slots: Slot[]; unit: "hour" | "day" }) {
  const [at, setAt] = useState<number | null>(null);
  const count = (d: Slot) => d.website + d.email;
  const total = slots.reduce((n, d) => n + count(d), 0);
  const max = Math.max(4, Math.ceil(Math.max(...slots.map(count)) / 4) * 4);
  const shown = at === null ? null : slots[at];
  const name = (d: Slot) => `${unit === "hour" ? hourName(d.at) : dayName(d.at, true)}: ${d.website} website, ${d.email} email`;
  const ends = unit === "hour" ? [slots[0], slots[12], slots[23]].map((d) => hourName(d.at)) : [dayName(slots[0].at), dayName(slots[Math.floor((slots.length - 1) / 2)].at), "Today"];
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 text-[13px] text-soft">
        <div className="flex gap-4">{[...SOURCES].reverse().map(([k, label, fill]) => <span key={k} className="flex items-center gap-1.5"><span aria-hidden className={cn("size-2.5 rounded-[3px]", fill)} />{label}</span>)}</div>
        <span className="tabular-nums">{shown ? name(shown) : `${total} ${total === 1 ? "enquiry" : "enquiries"}`}</span>
      </div>
      <div className="flex gap-3">
        <div aria-hidden className="flex h-44 w-5 flex-col justify-between text-right text-[12px] leading-none tabular-nums text-mute">{[max, max / 2, 0].map((n) => <span key={n}>{n}</span>)}</div>
        <div className="relative flex h-44 min-w-0 flex-1 items-end" onMouseLeave={() => setAt(null)}>
          {[0, 50, 100].map((y) => <span key={y} aria-hidden className={cn("absolute inset-x-0 h-px", y === 0 ? "bg-line-strong" : "bg-line")} style={{ bottom: `${y}%` }} />)}
          {total === 0 && <p className="absolute inset-0 grid place-items-center text-mute"><span className="bg-surface px-3">No enquiries in this period</span></p>}
          {slots.map((d, i) => {
            const bar = (
              <motion.span initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ duration: 0.4, delay: i * 0.008, ease: [0.2, 0.8, 0.2, 1] }} className="flex h-full w-[60%] max-w-6 origin-bottom flex-col justify-end gap-0.5">
                {SOURCES.filter(([k]) => d[k] > 0).map(([k, , fill], n) => <span key={k} className={cn(fill, n === 0 && "rounded-t-[4px]")} style={{ height: `${(d[k] / max) * 100}%` }} />)}
              </motion.span>);
            const box = cn("relative flex h-full min-w-0 flex-1 items-end justify-center rounded-[6px] transition-colors", at === i && "bg-hover/80");
            const on = { onMouseEnter: () => setAt(i), onFocus: () => setAt(i), onBlur: () => setAt(null) };
            return unit === "day" && count(d) > 0 ? <Link key={d.at} href={`/leads?day=${d.at.slice(0, 10)}`} aria-label={`${name(d)}. See these leads`} className={box} {...on}>{bar}</Link>
              : <span key={d.at} className={box} {...on}>{bar}</span>;
          })}
        </div>
      </div>
      <div aria-hidden className="ml-8 mt-2 flex justify-between text-[12px] text-mute">{ends.map((e, i) => <span key={i}>{e}</span>)}</div>
      <table className="sr-only"><caption>Enquiries by {unit}</caption><thead><tr><th>Time</th><th>Website</th><th>Email</th></tr></thead><tbody>{slots.filter(count).map((d) => <tr key={d.at}><td>{unit === "hour" ? hourName(d.at) : dayName(d.at, true)}</td><td>{d.website}</td><td>{d.email}</td></tr>)}</tbody></table>
    </div>
  );
}

const ORDER: Temperature[] = ["HOT", "WARM", "COLD", "NEEDS_REVIEW"];

/** One bar for every analysed lead, split by temperature. Each part opens those leads. */
export function TemperatureBar({ counts, days }: { counts: Record<string, number>; days: string }) {
  const total = ORDER.reduce((n, k) => n + (counts[k] ?? 0), 0);
  if (!total) return <p className="py-6 text-mute">No leads were ranked in this period.</p>;
  return (
    <div>
      <div className="flex h-2 gap-0.5" aria-hidden>
        {ORDER.filter((k) => counts[k]).map((k) => <motion.span key={k} initial={{ flexGrow: 0 }} animate={{ flexGrow: counts[k] }} transition={{ duration: 0.6, ease: [0.2, 0.8, 0.2, 1] }} className={cn("min-w-1.5 basis-0 rounded-full", TEMPERATURE[k].fill)} />)}
      </div>
      <ul className="-mx-2 mt-3">
        {ORDER.map((k) => {
          const { label, Icon, badge } = TEMPERATURE[k];
          const n = counts[k] ?? 0;
          return <li key={k}><Link href={`/leads?filter=${k.toLowerCase()}&days=${days}`} className="flex items-center gap-2.5 rounded-md px-2 py-[7px] transition-colors hover:bg-hover"><span className={cn("grid size-5 place-items-center rounded-[5px]", badge)}><Icon size={11} strokeWidth={2.3} aria-hidden /></span><span className="flex-1 text-soft">{label}</span><span className="font-medium tabular-nums">{n}</span><span className="w-9 text-right text-[12.5px] tabular-nums text-mute">{Math.round((n / total) * 100)}%</span></Link></li>;
        })}
      </ul>
    </div>
  );
}
