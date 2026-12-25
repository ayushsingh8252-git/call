import type { ReactNode } from "react";

/** Marks the exact words that were picked out of a message. */
export function marked(text: string, details: Record<string, string | null>): ReactNode[] {
  const low = text.toLowerCase();
  const spots = Object.entries(details).flatMap(([k, v]) => { const at = v ? low.indexOf(v.toLowerCase()) : -1; return at < 0 ? [] : [{ k, at, end: at + v!.length }]; }).sort((a, b) => a.at - b.at || b.end - a.end);
  const out: ReactNode[] = [];
  let from = 0;
  for (const s of spots) {
    if (s.at < from) continue;
    out.push(text.slice(from, s.at), <mark key={s.k} title={s.k}>{text.slice(s.at, s.end)}</mark>);
    from = s.end;
  }
  return [...out, text.slice(from)];
}
