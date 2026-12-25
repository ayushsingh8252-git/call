"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo } from "react";
import { Button, Empty, ErrorNote, Page, Panel, Skeleton, TemperatureBadge } from "@/components/ui";
import { Connection } from "@/components/shell";
import { Feed, RunControls } from "@/components/workspace/operations";
import { api } from "@/lib/api";
import { ago, sourceLabel, words } from "@/lib/format";
import type { LiveEvent, Run } from "@/lib/types";

export default function ActivityPage() {
  const runs = useQuery({ queryKey: ["runs", "activity"], queryFn: () => api<{ items: Run[] }>("/runs?limit=60") });
  const history = useInfiniteQuery({
    queryKey: ["events"], initialPageParam: "", queryFn: ({ pageParam }) => api<{ items: LiveEvent[] }>(`/events?limit=60${pageParam}`),
    getNextPageParam: (last) => (last.items.length === 60 ? `&before=${last.items.at(-1)!.id}` : undefined),
  });
  const events = history.data?.pages.flatMap((p) => p.items) ?? [];
  const names = useMemo(() => new Map(runs.data?.items.filter((r) => r.lead_id).map((r) => [r.lead_id!, r.lead!])), [runs.data]);
  const active = runs.data?.items.filter((r) => !r.finished_at) ?? [];
  const recent = runs.data?.items.filter((r) => r.finished_at).slice(0, 15) ?? [];
  const row = (r: Run) => (
    <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5">
      <div className="min-w-0"><p className="flex flex-wrap items-center gap-2">{r.lead_id ? <Link href={`/leads/${r.lead_id}`} className="font-medium hover:underline">{r.lead_name ?? r.lead}</Link> : <span className="font-medium">{r.title}</span>}{r.temperature && <TemperatureBadge value={r.temperature} />}</p><p className="text-[13px] text-mute">{sourceLabel(r.source)}, {ago(r.created_at)}: {r.error ?? r.wait_reason ?? words(r.state)}</p></div>
      <RunControls run={r} />
    </li>
  );
  return (
    <Page title="AI activity" intro="Every step the backend has taken, as it was recorded." action={<Connection />}>
      <ErrorNote error={runs.error ?? history.error} className="mb-4" />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="space-y-5">
          <Panel title={`Active workflows (${active.length})`} bodyClass="p-0">{!runs.data ? <Skeleton /> : active.length ? <ul className="divide-y divide-line">{active.map(row)}</ul> : <p className="px-4 py-4 text-mute">Nothing is running right now.</p>}</Panel>
          <Panel title="Finished" bodyClass="p-0">{!runs.data ? <Skeleton /> : recent.length ? <ul className="divide-y divide-line">{recent.map(row)}</ul> : <p className="px-4 py-4 text-mute">No finished workflows yet.</p>}</Panel>
        </div>
        <Panel title="Event log">
          {!history.data ? <Skeleton rows={10} /> : events.length ? <><Feed events={events} showLead={(id) => names.get(id)} />{history.hasNextPage && <Button className="mt-4" busy={history.isFetchingNextPage} onClick={() => history.fetchNextPage()}>Load older</Button>}</> : <Empty title="No events yet" />}
        </Panel>
      </div>
    </Page>
  );
}
