"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Flame, Hand, PhoneCall, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useLive } from "@/lib/live";
import type { LiveEvent } from "@/lib/types";

/** Only moments someone would want to be interrupted for. */
function notable(e: LiveEvent): [LucideIcon, string] | null {
  if (e.type === "lead.classified" && e.result.temperature === "HOT") return [Flame, "A hot lead just came in"];
  if (e.type === "handover.created") return [Hand, "A lead needs a person"];
  if (e.type === "call.accepted") return [PhoneCall, "The assistant is on a call"];
  return null;
}

export function Toasts() {
  const { events } = useLive();
  const seen = useRef<number | null>(null);
  const [shown, setShown] = useState<LiveEvent[]>([]);

  useEffect(() => {
    if (!events.length) return;
    const last = seen.current;
    seen.current = events.at(-1)!.id;
    if (last === null) return; // history, not news
    const fresh = events.filter((e) => e.id > last && notable(e) && Date.now() - new Date(e.created_at).getTime() < 60_000);
    if (!fresh.length) return;
    setShown((s) => [...s, ...fresh].slice(-3));
    for (const e of fresh) setTimeout(() => setShown((s) => s.filter((x) => x.id !== e.id)), 7000);
  }, [events]);

  return (
    <div aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(92vw,340px)] flex-col gap-2">
      <AnimatePresence>
        {shown.map((e) => {
          const [Icon, title] = notable(e)!;
          return (
            <motion.div key={e.id} layout initial={{ opacity: 0, y: 24, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, x: 40 }} transition={{ duration: 0.2 }}
              className="pointer-events-auto flex items-start gap-3 rounded-lg bg-surface p-3.5 shadow-pop">
              <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />
              <div className="min-w-0 flex-1"><p className="font-medium">{title}</p>{e.lead_id && <Link href={`/leads/${e.lead_id}`} className="text-[13px] text-mute underline underline-offset-2 hover:text-fg">See the lead</Link>}</div>
              <button type="button" aria-label="Dismiss" onClick={() => setShown((s) => s.filter((x) => x.id !== e.id))} className="p-0.5 text-mute hover:text-fg"><X size={15} /></button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
