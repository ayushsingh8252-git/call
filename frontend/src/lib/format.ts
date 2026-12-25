import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { Temperature } from "./types";

export const cn = (...v: ClassValue[]) => twMerge(clsx(v));
export const words = (v: string) => { const s = v.replaceAll("_", " ").toLowerCase(); return s.charAt(0).toUpperCase() + s.slice(1); };
export const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-GB");
export const dateTime = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function ago(iso: string, now = Date.now()): string {
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  if (s < 604800) return `${Math.round(s / 86400)}d ago`;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

/** Measured by the backend, never by the browser. */
export function took(from?: string, to?: string | null): string | null {
  if (!from || !to) return null;
  const ms = new Date(to).getTime() - new Date(from).getTime();
  if (ms < 1) return null;
  return ms < 1000 ? `${ms} ms` : ms < 60_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 60_000)} min`;
}

export const duration = (s: number | null) => (s === null ? "—" : s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`);
export const sourceLabel = (s: string) => ({ website_form: "Website", email: "Email", manual: "Manual" })[s] ?? words(s);

export function due(iso: string, now = Date.now()): string {
  const min = Math.round((new Date(iso).getTime() - now) / 60_000);
  const n = Math.max(1, Math.abs(min));
  const span = n < 60 ? `${n}m` : n < 1440 ? `${Math.round(n / 60)}h` : `${Math.round(n / 1440)}d`;
  return min < 0 ? `${span} overdue` : `Due in ${span}`;
}

export const LEAD_STATUSES = ["new", "qualified", "contacted", "human_follow_up", "won", "lost", "closed"];

/** Lower is sooner. Someone ready to buy comes before someone who is only looking. */
export const urgency = (t: Temperature | null) => ({ HOT: 0, NEEDS_REVIEW: 1, WARM: 2, COLD: 3 })[t ?? "COLD"];
