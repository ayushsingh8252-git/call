"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronsUpDown, Menu, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { useLive } from "@/lib/live";
import { NAV } from "@/lib/nav";
import { useSession } from "@/lib/session";
import type { Status } from "@/lib/types";
import { Logo } from "./logo";
import { CommandPalette } from "./palette";
import { Toasts } from "./toasts";
import { Avatar, Tag } from "./ui";

export function Connection() {
  const { connection } = useLive();
  return connection === "live" ? <Tag tone="ok">Live</Tag> : <Tag tone="warn">{connection === "connecting" ? "Connecting" : "Reconnecting"}</Tag>;
}

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { me, workspace, switchTo } = useSession();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState(false);
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status"), refetchInterval: 15_000 });
  const waiting = status.data?.needs_person ?? 0;
  useEffect(() => setOpen(false), [path]);

  return (
    <div className="flex min-h-dvh lg:pl-[232px]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-ink focus:px-3 focus:py-2 focus:text-white">Skip to content</a>
      {open && <button type="button" aria-label="Close menu" onClick={() => setOpen(false)} className="fixed inset-0 z-30 bg-ink/30 lg:hidden" />}
      <aside className={cn("fixed inset-y-0 left-0 z-40 flex w-[232px] flex-col border-r border-line bg-raised transition-[translate,visibility] duration-200 lg:visible lg:translate-x-0", !open && "invisible -translate-x-full")}>
        <div className="flex h-13 items-center border-b border-line px-3">
          <div className="relative flex min-w-0 flex-1 items-center gap-2 rounded-md px-1.5 py-1 transition-colors hover:bg-hover">
            <Logo /><span className="truncate font-medium">{workspace.name}</span>{workspace.is_demo && <span className="shrink-0 text-[12px] text-mute">Demo</span>}
            <ChevronsUpDown size={13} className="ml-auto shrink-0 text-mute" aria-hidden />
            <select aria-label="Switch workspace" value={workspace.id} onChange={(e) => switchTo(e.target.value)} className="absolute inset-0 w-full opacity-0">
              {me.workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}{w.is_demo ? " (demo)" : ""}</option>)}
            </select>
          </div>
          <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="ml-1 p-1.5 text-mute hover:text-fg lg:hidden"><X size={17} /></button>
        </div>
        <div className="p-3">
          <button type="button" onClick={() => setSearch(true)} className="flex w-full items-center gap-2 rounded-md border border-line-strong bg-surface px-2.5 py-1.5 text-[13px] text-mute transition-colors hover:text-fg">
            <Search size={14} />Search<kbd className="ml-auto font-mono text-[11px]">Ctrl K</kbd>
          </button>
        </div>
        <nav aria-label="Main" className="flex-1 space-y-px overflow-y-auto px-3">
          {NAV.map(([href, label, Icon]) => {
            const active = path.startsWith(href);
            return (
              <Link key={href} href={href} aria-current={active ? "page" : undefined}
                className={cn("flex items-center gap-2.5 rounded-md px-2 py-[7px] text-[13.5px] font-medium text-soft transition-colors hover:bg-hover hover:text-fg", active && "bg-[#e9e9eb] text-fg hover:bg-[#e9e9eb]")}>
                <Icon size={16} strokeWidth={1.8} className={active ? "text-fg" : "text-mute"} />{label}
                {href === "/follow-ups" && waiting > 0 && <span title={`${waiting} waiting for a person`} className="ml-auto text-[12.5px] tabular-nums text-mute">{waiting}</span>}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center gap-2.5 border-t border-line px-4 py-3"><Avatar name={me.full_name} className="size-6 text-[10px]" /><p className="min-w-0 flex-1 truncate text-[13px]">{me.full_name}</p><Connection /></div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-20 flex h-13 items-center gap-2 border-b border-line bg-surface px-3 lg:hidden">
          <button type="button" onClick={() => setOpen(true)} aria-label="Open menu" className="p-2"><Menu size={18} /></button>
          <Logo size={20} /><span className="truncate font-medium">{workspace.name}</span>
          <button type="button" onClick={() => setSearch(true)} aria-label="Search" className="ml-auto p-2"><Search size={17} /></button><Connection />
        </div>
        <main id="main" className="min-w-0 flex-1">{children}</main>
      </div>
      <CommandPalette open={search} setOpen={setSearch} />
      <Toasts />
    </div>
  );
}
