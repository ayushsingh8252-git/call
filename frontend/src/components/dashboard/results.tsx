"use client";

import Link from "next/link";
import { DailyChart, TemperatureBar } from "@/components/charts";
import { Panel, Tabs } from "@/components/ui";
import { cn } from "@/lib/format";
import type { Overview } from "@/lib/types";

export type Range = "1" | "7" | "30";
const LABEL: Record<string, string> = { leads: "New leads", qualified: "Hot or warm", called: "Called", answered: "Answered", won: "Won" };
const PERIOD: Record<Range, [string, string]> = { 1: ["Today", "yesterday by this time"], 7: ["Last 7 days", "the 7 days before"], 30: ["Last 30 days", "the 30 days before"] };
const speed = (s: number) => (s < 1 ? "under 1 sec" : s < 90 ? `${Math.round(s)} sec` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} hr`);

export function Results({ data, range, setRange, stale }: { data: Overview; range: Range; setRange: (r: Range) => void; stale: boolean }) {
  const total = data.stages[0].count;
  const [, before] = PERIOD[range];
  return (
    <section aria-labelledby="results" className="mt-8">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-baseline gap-x-3"><h2 id="results" className="heading text-[17px]">Results</h2><p className="text-[13px] text-mute">Compared with {before}</p></div>
        <Tabs label="Period" value={range} onChange={setRange} options={[["1", "Today"], ["7", "7 days"], ["30", "30 days"]]} />
      </div>
      <div aria-busy={stale} className={cn("transition-opacity", stale && "opacity-55")}>
        <ol aria-label="From new lead to sale" className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line shadow-card sm:grid-cols-5">
          {data.stages.map((s, i) => {
            const share = total ? s.count / total : 0;
            const diff = s.count - s.before;
            return (
              <li key={s.key} className={cn("bg-surface", i === 0 && "max-sm:col-span-2")}>
                <Link href={`/leads?filter=${s.filter}&days=${range}`} className="flex h-full flex-col px-4 pb-4 pt-3.5 transition-colors hover:bg-raised">
                  <span className="text-[13px] text-mute">{LABEL[s.key]}</span>
                  <span className="mt-0.5 flex items-baseline gap-2"><span className="text-[28px] font-medium leading-tight tracking-[-0.03em] tabular-nums">{s.count.toLocaleString("en-IN")}</span>
                    {(s.count > 0 || s.before > 0) && <span className="text-[12.5px] tabular-nums text-mute"><span aria-hidden>{diff > 0 ? `+${diff}` : diff < 0 ? `−${-diff}` : "same"}</span><span className="sr-only">{`${s.before} in ${before}`}</span></span>}</span>
                  <span aria-hidden className="mt-3 h-1 overflow-hidden rounded-full bg-hover"><span className="block h-full rounded-full bg-ink transition-[width] duration-500" style={{ width: `${share * 100}%` }} /></span>
                  <span className="mt-1.5 text-[12.5px] tabular-nums text-mute">{i === 0 ? PERIOD[range][0] : total ? `${Math.round(share * 100)}% of new leads` : "No new leads"}</span>
                </Link>
              </li>
            );
          })}
        </ol>
        <div className="mt-4 grid gap-4 lg:grid-cols-[1.6fr_1fr]">
          <Panel title={data.unit === "hour" ? "Enquiries by hour" : "Enquiries by day"}><DailyChart slots={data.series} unit={data.unit} /></Panel>
          <Panel title="How ready they are" action={data.median_seconds_to_qualify !== null && <span title="Median time from an enquiry arriving to its verdict" className="text-[13px] text-mute">Ranked in {speed(data.median_seconds_to_qualify)}</span>}><TemperatureBar counts={data.temperatures} days={range} /></Panel>
        </div>
      </div>
    </section>
  );
}
