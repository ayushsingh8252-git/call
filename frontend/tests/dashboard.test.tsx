import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import OverviewPage from "@/app/(app)/overview/page";
import type { Handover, Overview } from "@/lib/types";
import { lead } from "./fixtures";
import { HttpFailure, mount, requests, serve } from "./setup";

const soon = (hours: number) => new Date(Date.now() + hours * 3_600_000).toISOString();
const handover = (id: string, name: string, temperature: "HOT" | "COLD", hours: number): Handover => ({
  id, lead_id: `lead-${id}`, lead: "LEAD-1", lead_name: name, reason: "The customer asked for a person", reason_code: "wants_human", recommended_action: `Ring ${name}`, status: "open",
  assigned_to: null, due_at: soon(hours), created_at: soon(-1), context: { enquiry: null, summary: null, temperature, missing_information: [], customer: {} },
});
const overview: Overview = {
  days: 7, stages: [["leads", "all", 4, 1], ["qualified", "qualified", 2, 2], ["called", "called", 1, 0], ["answered", "call_completed", 1, 0], ["won", "won", 0, 0]].map(([key, filter, count, before]) => ({ key, filter, count, before })) as Overview["stages"],
  unit: "day", series: Array.from({ length: 7 }, (_, i) => ({ at: `2026-12-${19 + i}T00:00:00`, website: i === 6 ? 4 : 0, email: 0 })), median_seconds_to_qualify: 3, temperatures: { HOT: 1, WARM: 1 },
  enquiries_ever: 4, last_enquiry_at: soon(-2), ai_usage: { requests: 0, tokens: 0, cost_usd: 0 }, recent_leads: [lead],
};
const health = { state: "ok", label: "Ready" };
const base = (handovers: Handover[]) => ({
  "GET /overview": overview, "GET /handovers": { items: handovers }, "GET /follow-ups": { items: [] }, "GET /runs": { items: [] }, "GET /status": { ai: health, email: health, voice: health, active_runs: 0, needs_person: 0, last_event_at: null },
  "GET /integrations": { gmail: { connected: false }, ai: [], sarvam: { enabled: false }, website: { keys: [] } }, "GET /leads/lead-a": lead, "GET /leads/lead-b": lead,
});

it("puts the hottest customer first, and Done can be undone", async () => {
  let open = [handover("a", "Meera Iyer", "COLD", -3), handover("b", "Rahul Sharma", "HOT", 2)];
  const all = open;
  serve({ ...base(open), "GET /handovers": () => ({ items: open }), "PATCH /handovers/b": (init: RequestInit) => { open = JSON.parse(String(init.body)).action === "resolve" ? all.slice(0, 1) : all; return {}; } });
  mount(<OverviewPage />);
  expect(await screen.findByText("2 customers are waiting for you")).toBeVisible();
  expect(screen.getByText("One is hot, one is overdue.")).toBeVisible();
  const todo = within(screen.getByRole("region", { name: /To do now/ }));
  const rows = () => todo.getAllByRole("button", { expanded: undefined }).filter((b) => b.dataset.row).map((b) => b.textContent);
  expect(rows()[0]).toContain("Rahul Sharma");
  await userEvent.click(todo.getAllByRole("button", { name: "Mark Rahul Sharma done" })[0]);
  expect(await screen.findByText("Meera Iyer is waiting for you")).toBeVisible();
  await userEvent.click(todo.getByRole("button", { name: "Undo" }));
  await waitFor(() => expect(rows()[0]).toContain("Rahul Sharma"));
  expect(requests.filter((r) => r.route === "PATCH /handovers/b").map((r) => JSON.parse(String(r.init.body)).action)).toEqual(["resolve", "reopen"]);
});

it("brings a customer back when the server refuses", async () => {
  serve({ ...base([handover("a", "Meera Iyer", "COLD", 3)]), "PATCH /handovers/a": () => new HttpFailure(409, { detail: "This handover is already resolved." }) });
  mount(<OverviewPage />);
  await userEvent.click((await screen.findAllByRole("button", { name: "Mark Meera Iyer done" }))[0]);
  expect(await screen.findByRole("alert")).toHaveTextContent("already resolved");
  expect(screen.getAllByRole("button", { name: "Mark Meera Iyer done" })[0]).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
});

it("every figure opens the leads behind it, for the same period", async () => {
  serve(base([]));
  mount(<OverviewPage />);
  expect(await screen.findByText("You are all caught up")).toBeVisible();
  const stages = within(screen.getByRole("list", { name: "From new lead to sale" }));
  expect(stages.getByRole("link", { name: /Hot or warm/ })).toHaveAttribute("href", "/leads?filter=qualified&days=7");
  expect(stages.getByText("50% of new leads")).toBeVisible();
  expect(screen.getByRole("link", { name: /4 website, 0 email/ })).toHaveAttribute("href", "/leads?day=2026-12-25");
});

it("guides an empty workspace instead of showing zeros", async () => {
  serve({ ...base([]), "GET /overview": { ...overview, enquiries_ever: 0, recent_leads: [] } });
  mount(<OverviewPage />);
  expect(await screen.findByText("Get your first lead in")).toBeVisible();
  expect(screen.getByRole("link", { name: /Send a test enquiry/ })).toHaveAttribute("href", "/workspace");
  expect(screen.queryByText("Results")).toBeNull();
});
