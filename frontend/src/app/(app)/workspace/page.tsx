"use client";

import { useEffect, useRef, useState } from "react";
import { EnquiryForm } from "@/components/workspace/enquiry-form";
import { InboxPanel } from "@/components/workspace/inbox";
import { Operations } from "@/components/workspace/operations";
import { StatusBar } from "@/components/workspace/status-bar";
import { useLive } from "@/lib/live";

export default function WorkspacePage() {
  const { events } = useLive();
  const [selected, setSelected] = useState<string | null>(null);
  const operations = useRef<HTMLDivElement>(null);
  const seen = useRef<number | null>(null);

  // Follow new work as it arrives, without moving away from it when the page first loads.
  useEffect(() => {
    const newest = events.at(-1)?.id ?? 0;
    if (seen.current !== null) {
      const started = events.filter((e) => e.id > seen.current! && e.type === "enquiry.received").at(-1);
      if (started?.run_id) setSelected(started.run_id);
    }
    if (events.length) seen.current = newest;
  }, [events]);

  return (
    <div className="flex flex-col xl:h-dvh xl:min-h-[640px]">
      <h1 className="sr-only">Lead workspace</h1>
      <StatusBar />
      <div className="grid items-start gap-4 p-4 sm:px-6 md:grid-cols-2 xl:min-h-0 xl:flex-1 xl:grid-cols-[minmax(300px,0.95fr)_minmax(300px,1fr)_minmax(340px,1.1fr)] xl:grid-rows-[minmax(0,1fr)] xl:items-stretch">
        <EnquiryForm onSubmitted={(r) => {
          setSelected(r.run_id);
          if (window.matchMedia("(max-width: 1279px)").matches) operations.current?.scrollIntoView({ behavior: "smooth", block: "start" });
        }} />
        <InboxPanel />
        <div ref={operations} className="flex min-w-0 scroll-mt-14 flex-col md:col-span-2 xl:col-span-1 xl:min-h-0 *:flex-1"><Operations selected={selected} onSelect={setSelected} /></div>
      </div>
    </div>
  );
}
