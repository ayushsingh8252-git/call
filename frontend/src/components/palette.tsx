"use client";

import { useQuery } from "@tanstack/react-query";
import { CornerDownLeft, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { NAV } from "@/lib/nav";
import { useSession } from "@/lib/session";
import type { Lead } from "@/lib/types";
import { Avatar, TemperatureBadge } from "./ui";

/** Ctrl K, Cmd K or "/": jump to any page or lead. */
export function CommandPalette({ open, setOpen }: { open: boolean; setOpen: (v: boolean) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const { workspace } = useSession();
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const q = text.trim(); // not deferred: Enter must act on what was just typed
  const leads = useQuery({ queryKey: ["leads", "palette", workspace.id, q], enabled: open, queryFn: () => api<{ items: Lead[] }>(`/leads?limit=6&q=${encodeURIComponent(q)}`) });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest?.("input, textarea, select, [contenteditable]");
      if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) { e.preventDefault(); setOpen(true); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);
  useEffect(() => {
    if (open && !dialog.current?.open) { setText(""); setAt(0); dialog.current?.showModal(); }
    if (!open && dialog.current?.open) dialog.current.close();
  }, [open]);

  const pages = NAV.filter(([, label]) => label.toLowerCase().includes(q.toLowerCase()));
  const people = leads.data?.items ?? [];
  const hrefs = [...pages.map(([href]) => href as string), ...people.map((l) => `/leads/${l.id}`)];
  const go = (href?: string) => { if (href) { setOpen(false); router.push(href); } };
  const row = (i: number) => cn("flex w-full items-center gap-3 rounded-md px-3 py-2 text-left", i === at && "bg-hover");

  return (
    <dialog ref={dialog} aria-label="Search" onClose={() => setOpen(false)} onClick={(e) => e.target === dialog.current && setOpen(false)}
      className="mx-auto mt-[14vh] w-[min(92vw,580px)] rounded-lg bg-surface text-fg shadow-pop backdrop:bg-ink/25 open:animate-[word-in_.16s_ease-out]">
      {open && (
        <div onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setAt((n) => Math.min(n + 1, hrefs.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setAt((n) => Math.max(n - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); go(hrefs[at]); }
        }}>
          <div className="flex items-center gap-3 border-b border-line px-5">
            <Search size={18} className="text-mute" aria-hidden />
            <input autoFocus aria-label="Search pages and leads" placeholder="Jump to a page or a lead" value={text} onChange={(e) => { setText(e.target.value); setAt(0); }} className="h-12 flex-1 bg-transparent text-[15px] outline-none placeholder:text-mute" />
          </div>
          <div className="max-h-[50vh] overflow-y-auto p-2">
            {pages.map(([href, label, Icon], i) => <button key={href} type="button" onMouseMove={() => setAt(i)} onClick={() => go(href)} className={row(i)}><Icon size={17} className="text-mute" />{label}{i === at && <CornerDownLeft size={14} className="ml-auto text-mute" />}</button>)}
            {people.length > 0 && <p className="px-3 pb-1 pt-3 text-[12.5px] text-mute">Leads</p>}
            {people.map((l, n) => { const i = pages.length + n; return <button key={l.id} type="button" onMouseMove={() => setAt(i)} onClick={() => go(`/leads/${l.id}`)} className={row(i)}><Avatar name={l.name ?? l.email ?? "?"} className="size-6 text-[10px]" /><span className="min-w-0 flex-1 truncate">{l.name ?? l.email ?? l.public_id}</span><TemperatureBadge value={l.temperature} /></button>; })}
            {hrefs.length === 0 && !leads.isFetching && <p className="px-3 py-8 text-center text-mute">Nothing matches “{q}”.</p>}
          </div>
        </div>
      )}
    </dialog>
  );
}
