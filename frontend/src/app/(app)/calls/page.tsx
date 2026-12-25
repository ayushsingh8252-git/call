"use client";

import { useQuery } from "@tanstack/react-query";
import { PhoneCall } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Avatar, ButtonLink, CallTag, Empty, ErrorNote, Page, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, duration, words } from "@/lib/format";
import type { Call, Status } from "@/lib/types";

export default function CallsPage() {
  const router = useRouter();
  const { data, error, refetch } = useQuery({ queryKey: ["calls"], queryFn: () => api<{ items: Call[] }>("/calls") });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status") });
  const ready = status.data?.voice.state === "ok";
  const td = "px-3 py-2.5 first:pl-4";
  return (
    <Page title="Voice calls">
      <div className="overflow-x-auto rounded-lg border border-line bg-surface shadow-card">
        {error && !data ? <ErrorNote error={error} retry={() => refetch()} className="m-4" /> : !data ? <Skeleton rows={6} /> : data.items.length === 0 ? (
          ready ? <Empty icon={PhoneCall} title="No calls yet">A call appears here when an eligible lead is dialled.</Empty>
            : <Empty icon={PhoneCall} title="Voice provider not configured" action={<ButtonLink href="/integrations">Set up Sarvam</ButtonLink>}>Leads are still collected and analysed. Calls start once Sarvam is connected and switched on.</Empty>
        ) : (
          <table className="w-full min-w-[960px] text-[13.5px]">
            <thead className="border-b border-line"><tr>{["Lead", "Status", "Outcome", "Duration", "Started", "Phone", "Transcript", "Recording", "Provider call ID"].map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2 text-left font-normal text-[12.5px] text-mute first:pl-4">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">{data.items.map((c) => (
              <tr key={c.id} onClick={() => router.push(`/calls/${c.id}`)} className="cursor-pointer hover:bg-raised">
                <td className={td}><Link href={`/calls/${c.id}`} onClick={(e) => e.stopPropagation()} className="flex items-center gap-3 font-medium hover:underline"><Avatar name={c.lead_name ?? c.lead} />{c.lead_name ?? c.lead}</Link></td>
                <td className={td}><CallTag status={c.status} />{c.error && <p className="mt-0.5 max-w-56 text-[12px] text-mute">{c.error}</p>}</td>
                <td className={td}>{c.outcome ? words(c.outcome) : "—"}</td><td className={`${td} tabular-nums`}>{duration(c.duration_seconds)}</td>
                <td className={`${td} whitespace-nowrap`}>{c.initiated_at ? dateTime(c.initiated_at) : "—"}</td>
                <td className={`${td} whitespace-nowrap font-mono text-[12px]`}>{c.phone}</td>
                <td className={td}>{c.transcript_available ? "Available" : "—"}</td><td className={td}>{c.recording_available ? "Available" : "—"}</td>
                <td className={`${td} font-mono text-[12px] text-soft`}>{c.provider_call_id ? c.provider_call_id.slice(0, 13) : "—"}</td>
              </tr>))}</tbody>
          </table>
        )}
      </div>
    </Page>
  );
}
