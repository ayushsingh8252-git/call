"use client";

import { motion } from "framer-motion";
import Link from "next/link";
import { useState } from "react";
import { cn } from "@/lib/format";
import type { Temperature } from "@/lib/types";
import { TEMPERATURE } from "./ui";

export type Day = { date: string; website: number; email: number };
const dayName = (iso: string, long = false) => new Date(`${iso}T00:00`).toLocaleDateString("en-GB", long ? { weekday: "short", day: "numeric", month: "short" } : { day: "numeric", month: "short" });
const SOURCES = [["email", "Email", "bg-[#9a9da6]"], ["website", "Website", "bg-ink"]] as const;

/** Enquiries per day, stacked by where they came from. */
export function DailyChart({ days }: { days: Day[] }) {
  const [at, setAt] = useState<number | null>(null);
  const top = Math.max(...days.map((d) => d.website + d.email));
  const max = Math.max(4, Math.ceil(top / 4) * 4);
  const shown = at === null ? null : days[at];
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 text-[13px] text-soft">
        <div className="flex gap-4">{[...SOURCES].reverse().map(([k, label, fill]) => <span key={k} className="flex items-center gap-1.5"><span aria-hidden className={cn("size-2.5 rounded-[3px]", fill)} />{label}</span>)}</div>
        <span className="tabular-nums">{shown ? `${dayName(shown.date, true)}: ${shown.website} website, ${shown.email} email` : "Last 14 days"}</span>
      </div>
      <div className="flex gap-3">
        <div aria-hidden className="flex h-44 w-5 flex-col justify-between text-right text-[12px] leading-none tabular-nums text-mute">{[max, max / 2, 0].map((n) => <span key={n}>{n}</span>)}</div>
        <div className="relative flex h-44 flex-1 items-end" onMouseLeave={() => setAt(null)}>
          {[0, 50, 100].map((y) => <span key={y} aria-hidden className={cn("absolute inset-x-0 h-px", y === 0 ? "bg-line-strong" : "bg-line")} style={{ bottom: `${y}%` }} />)}
          {days.map((d, i) => (
            <button key={d.date} type="button" aria-label={`${dayName(d.date, true)}: ${d.website} website, ${d.email} email`} onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)}
              className={cn("relative flex h-full flex-1 cursor-default items-end justify-center rounded-[6px] transition-colors", at === i && "bg-hover/80")}>
              <motion.span initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ duration: 0.5, delay: i * 0.025, ease: [0.2, 0.8, 0.2, 1] }} className="flex h-full w-[52%] max-w-5 origin-bottom flex-col justify-end gap-0.5">
                {SOURCES.filter(([k]) => d[k] > 0).map(([k, , fill], n) => <span key={k} className={cn(fill, n === 0 && "rounded-t-[3px]")} style={{ height: `${(d[k] / max) * 100}%` }} />)}
              </motion.span>
            </button>
          ))}
        </div>
      </div>
      <div aria-hidden className="ml-8 mt-2 flex justify-between text-[12px] text-mute"><span>{dayName(days[0].date)}</span><span>Today</span></div>
    </div>
  );
}

const ORDER: Temperature[] = ["HOT", "WARM", "COLD", "NEEDS_REVIEW"];

/** One bar for every analysed lead, split by temperature. Each part opens those leads. */
export function TemperatureBar({ counts }: { counts: Record<string, number> }) {
  const total = ORDER.reduce((n, k) => n + (counts[k] ?? 0), 0);
  if (!total) return <p className="py-6 text-mute">No leads analysed yet. The first enquiry fills this in.</p>;
  return (
    <div>
      <div className="flex h-2 gap-0.5" aria-hidden>
        {ORDER.filter((k) => counts[k]).map((k) => <motion.span key={k} initial={{ flexGrow: 0 }} animate={{ flexGrow: counts[k] }} transition={{ duration: 0.6, ease: [0.2, 0.8, 0.2, 1] }} className={cn("min-w-1.5 basis-0 rounded-full", TEMPERATURE[k].fill)} />)}
      </div>
      <ul className="-mx-2 mt-3">
        {ORDER.map((k) => {
          const { label, Icon, badge } = TEMPERATURE[k];
          const n = counts[k] ?? 0;
          return <li key={k}><Link href={`/leads?filter=${k.toLowerCase()}`} className="flex items-center gap-2.5 rounded-md px-2 py-[7px] transition-colors hover:bg-hover"><span className={cn("grid size-5 place-items-center rounded-[5px]", badge)}><Icon size={11} strokeWidth={2.3} aria-hidden /></span><span className="flex-1 text-soft">{label}</span><span className="font-medium tabular-nums">{n}</span><span className="w-9 text-right text-[12.5px] tabular-nums text-mute">{Math.round((n / total) * 100)}%</span></Link></li>;
        })}
      </ul>
    </div>
  );
}
