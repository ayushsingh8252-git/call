import { expect, test } from "@playwright/test";
import { call, consoleErrors, signIn, step } from "./helpers";

test("email enquiry runs the same workflow, and a newsletter does not become a lead", async ({ page }) => {
  const ws = await signIn(page, { demo: true });
  await call(page, ws, "PUT", "/integrations/ai/gemini", { api_key: "stub-key-123456" });
  const inbox = page.locator("section").filter({ has: page.getByRole("heading", { name: /Email inbox/ }) });

  await inbox.getByRole("button", { name: "Property enquiry" }).click();
  await expect(inbox.getByText("LEAD-1001")).toBeVisible();
  await expect(inbox.getByText("Hot", { exact: true })).toBeVisible();
  // A phone number in an email is not permission to call it.
  await expect(step(page, "eligibility")).toContainText("has not consented");
  await expect(step(page, "call")).toHaveAttribute("data-status", "skipped");
  await expect(step(page, "handover")).toHaveAttribute("data-status", "completed");
  await expect(page.locator('[data-event="lead.created"]')).toBeVisible();

  await inbox.getByRole("button", { name: "Newsletter" }).click();
  await expect(inbox.getByText("Not an enquiry")).toBeVisible();
  expect((await call(page, ws, "GET", "/leads")).total).toBe(1);

  await inbox.getByRole("button", { name: /Looking for a 2BHK/ }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByText("You can reach me on +91 98765 43210.")).toBeVisible();
  await sheet.getByRole("link", { name: "Open lead" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Rahul Sharma" })).toBeVisible();
  await expect(page.getByText("Demo lead")).toBeVisible();
  expect(consoleErrors(page)).toEqual([]);
});
