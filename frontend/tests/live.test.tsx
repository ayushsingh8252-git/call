import { act, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { LiveProvider, mergeEvents, useLive } from "@/lib/live";
import { event } from "./fixtures";
import { mount, serve } from "./setup";

class FakeSocket {
  static all: FakeSocket[] = [];
  readyState = 1;
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(readonly url: string) { FakeSocket.all.push(this); }
  close() { this.readyState = 3; this.onclose?.(); }
  say(data: unknown) { act(() => this.onmessage?.({ data: JSON.stringify(data) })); }
}
const latest = () => FakeSocket.all.at(-1)!;

function Probe() {
  const { connection, events } = useLive();
  return <><p>{connection}</p><ol>{events.map((e) => <li key={e.id}>{e.message}</li>)}</ol></>;
}

beforeEach(() => {
  FakeSocket.all = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  serve({ "GET /events/ticket": { url: "ws://api/ws", ticket: "t", last_id: 1 }, "GET /events": { items: [event(1)] } });
});

it("merges without duplicates and keeps order", () => {
  const current = [event(1), event(3)];
  expect(mergeEvents(current, [event(3)])).toBe(current);
  expect(mergeEvents(current, [event(2), event(3)]).map((e) => e.id)).toEqual([1, 2, 3]);
});

it("shows pushed events, and resumes after the last one when the connection drops", async () => {
  mount(<LiveProvider workspaceId="w1"><Probe /></LiveProvider>);
  await waitFor(() => expect(FakeSocket.all).toHaveLength(1));
  expect(latest().url).toContain("after=1");
  latest().say({ kind: "hello" });
  expect(await screen.findByText("live")).toBeVisible();
  latest().say({ kind: "event", event: event(2) });
  expect(await screen.findByText("event 2")).toBeVisible();

  act(() => latest().close());
  expect(screen.getByText("reconnecting")).toBeVisible();
  await waitFor(() => expect(FakeSocket.all).toHaveLength(2), { timeout: 3000 });
  expect(latest().url).toContain("after=2");
  latest().say({ kind: "hello" });
  latest().say({ kind: "event", event: event(3) });
  expect(await screen.findByText("event 3")).toBeVisible();
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
});
