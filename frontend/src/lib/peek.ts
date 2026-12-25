"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useRef } from "react";

/** The lead open beside the page lives in the address, so Back closes it and the link can be shared. */
export function usePeek(): [string | null, (id: string | null) => void] {
  const params = useSearchParams();
  const path = usePathname();
  const id = params.get("lead");
  const pushed = useRef(false);
  const show = useCallback((next: string | null) => {
    if (!next && pushed.current) { pushed.current = false; return window.history.back(); }
    const p = new URLSearchParams(params);
    if (next) p.set("lead", next); else p.delete("lead");
    const url = p.size ? `${path}?${p}` : path;
    if (next && !id) { pushed.current = true; window.history.pushState(null, "", url); } else window.history.replaceState(null, "", url);
  }, [id, params, path]);
  return [id, show];
}
