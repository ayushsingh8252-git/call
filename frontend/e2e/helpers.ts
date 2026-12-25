import { expect, type Page } from "@playwright/test";

export type Workspace = { id: string; is_demo: boolean };

/** The app has no sign-in. The test server alone can create a separate person per test, so tests do not share data. */
export async function signIn(page: Page, { demo = false } = {}): Promise<Workspace> {
  watchConsole(page);
  const res = await page.request.post("/api/e2e/person", { headers: { "X-Requested-With": "pickup" } });
  expect(res.ok(), await res.text()).toBe(true);
  const me = await (await page.request.get("/api/me")).json();
  const ws: Workspace = me.workspaces.find((w: Workspace) => w.is_demo === demo);
  await page.addInitScript((id) => localStorage.setItem("pickup.workspace", id), ws.id);
  await page.goto("/workspace");
  await expect(page.getByText("Live", { exact: true }).filter({ visible: true })).toBeVisible();
  return ws;
}

export function watchConsole(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  problems.set(page, errors);
}

const problems = new Map<Page, string[]>();
/** Console errors include CSP violations, so this also proves the policy fits the app. */
export const consoleErrors = (page: Page) => problems.get(page) ?? [];

export async function call(page: Page, ws: Workspace, method: string, path: string, data?: unknown) {
  const res = await page.request.fetch(`/api${path}`, { method, data, headers: { "X-Requested-With": "pickup", "X-Workspace-Id": ws.id } });
  expect(res.ok(), `${method} ${path}: ${res.status()} ${await res.text()}`).toBe(true);
  return res.status() === 204 ? null : res.json();
}

/** Picks a time zone where it is about midday, so the real calling-hours rule passes whenever the test runs. */
export async function makeItMidday(page: Page, ws: Workspace) {
  const offset = 13 - new Date().getUTCHours();
  const timezone = offset === 0 ? "Etc/GMT" : `Etc/GMT${offset > 0 ? "-" : "+"}${Math.abs(offset)}`;
  const { settings } = await call(page, ws, "GET", "/workspace");
  await call(page, ws, "PATCH", "/workspace", { settings: { ...settings, timezone, call_days: [0, 1, 2, 3, 4, 5, 6] } });
}

export const stub = (page: Page, state: Record<string, unknown>) => page.request.post("http://127.0.0.1:8099/control", { data: state });
export const step = (page: Page, key: string) => page.locator(`[data-step="${key}"]`);

export async function fillEnquiry(page: Page, over: Partial<Record<"name" | "phone" | "email" | "message", string>> = {}, consent = true) {
  const v = { name: "Rahul Sharma", phone: "98765 43210", email: "rahul@example.com", message: "I am looking for a 2BHK apartment in Vadodara. My budget is around ₹45 lakh.", ...over };
  const form = page.getByRole("region", { name: "Send us an enquiry" });
  await form.getByLabel("Full name").fill(v.name);
  await form.getByLabel("Phone").fill(v.phone);
  await form.getByLabel("Email").fill(v.email);
  await form.getByLabel("Message").fill(v.message);
  if (consent) await form.getByRole("checkbox").check();
  await form.getByRole("button", { name: "Submit enquiry" }).click();
}
