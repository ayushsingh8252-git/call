"use client";

import type { ReactNode } from "react";
import { Shell } from "@/components/shell";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { LiveProvider } from "@/lib/live";
import { SessionProvider, useSession } from "@/lib/session";

function Connected({ children }: { children: ReactNode }) {
  const { workspace } = useSession();
  return <LiveProvider key={workspace.id} workspaceId={workspace.id}><Shell>{children}</Shell></LiveProvider>;
}

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider fallback={(error, retry) => (
      <main className="grid min-h-dvh place-items-center p-6">{error ? <div className="space-y-3 text-center"><ErrorNote error={error} /><Button onClick={retry}>Try again</Button></div> : <span role="status" aria-label="Loading" className="text-mute"><Spinner className="size-5" /></span>}</main>
    )}><Connected>{children}</Connected></SessionProvider>
  );
}
