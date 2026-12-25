import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import CallPage from "@/app/(app)/calls/[id]/page";
import CallsPage from "@/app/(app)/calls/page";
import LeadPage from "@/app/(app)/leads/[id]/page";
import LeadsPage from "@/app/(app)/leads/page";
import { InboxPanel } from "@/components/workspace/inbox";
import { Operations } from "@/components/workspace/operations";
import { email, failedCall, lead, run } from "./fixtures";
import { HttpFailure, mount, nav, requests, serve } from "./setup";

const gmail = (connected: boolean) => ({ "GET /integrations": { gmail: { connected, error: null } } });

it("lists email with its processing and lead state, and shows HTML as plain text", async () => {
  serve({ ...gmail(true), "GET /emails": { items: [email, { ...email, id: "e2", subject: "Weekly offers", processing_status: "ignored", lead: null }], unread: 1 }, "GET /emails/e1": email });
  mount(<InboxPanel />);
  expect(await screen.findByText("1 unread")).toBeVisible();
  expect(screen.getByText("LEAD-1001")).toBeVisible();
  expect(screen.getByText("Not an enquiry")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: /Looking for a 2BHK/ }));
  expect(await screen.findByText(/<img src=x onerror=alert\(1\)> Hello/)).toBeVisible();
  expect(document.querySelector("img")).toBeNull();
});

it("says when no mailbox is connected", async () => {
  serve({ ...gmail(false), "GET /emails": { items: [], unread: 0 } });
  mount(<InboxPanel />);
  expect(await screen.findByText("No mailbox connected")).toBeVisible();
  expect(screen.getByRole("link", { name: "Connect Gmail" })).toHaveAttribute("href", "/integrations");
});

it("shows a waiting workflow as waiting, never as done", async () => {
  serve({ "GET /runs": { items: [run] }, "GET /runs/r1": run, "POST /runs/r1/pause": { ...run, paused: true } });
  mount(<Operations selected={null} onSelect={vi.fn()} />);
  const steps = within(await screen.findByRole("list", { name: "Workflow steps" }));
  expect(screen.getByRole("status")).toHaveTextContent("Waiting for Sarvam configuration");
  expect(steps.getByText("Needs setup")).toBeVisible();
  expect(steps.getByText("Pending")).toBeVisible();
  expect(steps.getByText("1 of 2 checks passed")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Pause" }));
  expect(requests.some((r) => r.route === "POST /runs/r1/pause")).toBe(true);
});

it("shows a lead with its analysis, and will not call while a workflow is active", async () => {
  nav.params = { id: "l1" };
  serve({ "GET /leads/l1": lead });
  mount(<LeadPage />);
  expect(await screen.findByRole("heading", { level: 1, name: "Rahul Sharma" })).toBeVisible();
  expect(screen.getByText("91% confidence")).toBeVisible();
  expect(screen.getByText("Purchase timeline")).toBeVisible();
  expect(screen.getByText("Customer agreed to calls")).toBeVisible();
  expect(screen.getByRole("button", { name: "Request AI call" })).toBeDisabled();
});

it("shows a failed call with the provider's reason and no invented transcript", async () => {
  nav.params = { id: "c1" };
  serve({ "GET /calls/c1": failedCall });
  mount(<CallPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("not authorised for this workspace");
  expect(screen.getByText("Sarvam has not supplied a transcript.")).toBeVisible();
  expect(screen.getByText("Not available for this call.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Load recording" })).toBeNull();
});

it("has useful empty states", async () => {
  serve({ "GET /calls": { items: [] }, "GET /status": { voice: { state: "setup", label: "Not configured" } }, "GET /leads": { items: [], total: 0 } });
  mount(<><CallsPage /><LeadsPage /></>);
  expect(await screen.findByText("Voice provider not configured")).toBeVisible();
  expect(await screen.findByText("No leads yet")).toBeVisible();
});

it("shows a server error and recovers on retry", async () => {
  serve({ "GET /leads": () => new HttpFailure(500, { detail: "Something went wrong on our side." }) });
  mount(<LeadsPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong on our side.");
  serve({ "GET /leads": { items: [lead], total: 1 } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("link", { name: "Rahul Sharma" })).toBeVisible();
});
