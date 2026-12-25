import { expect, test } from "@playwright/test";
import { call, consoleErrors, fillEnquiry, makeItMidday, signIn, step, stub } from "./helpers";

test("website enquiry: live workflow, honest waits, a call, and a handover", async ({ page }) => {
  const ws = await signIn(page);
  await makeItMidday(page, ws);

  // Submitted, saved, and paused at the first missing dependency. The page is never reloaded.
  await fillEnquiry(page);
  await expect(page.getByText("Your enquiry was saved as")).toBeVisible();
  await expect(step(page, "extract")).toHaveAttribute("data-status", "waiting_config");
  await expect(page.getByRole("status").filter({ hasText: "Waiting for a Gemini or Groq API key" })).toBeVisible();
  const { items } = await call(page, ws, "GET", "/leads");
  expect(items).toHaveLength(1);
  expect(items[0]).toMatchObject({ public_id: "LEAD-1001", phone: "+919876543210", source: "website_form" });

  // Adding the key resumes it, up to the voice stage.
  await page.getByRole("link", { name: "Set up" }).click();
  const gemini = page.getByRole("region", { name: "Gemini" });
  await gemini.getByLabel("API key").fill("stub-key-123456");
  await gemini.getByRole("button", { name: "Check and save" }).click();
  await expect(gemini.getByText("Configured", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Lead workspace" }).click();
  await expect(step(page, "classify")).toHaveAttribute("data-status", "completed");
  await expect(step(page, "call")).toHaveAttribute("data-status", "waiting_config");
  await expect(step(page, "handover")).toHaveAttribute("data-status", "pending");
  await expect(page.getByRole("status").filter({ hasText: "Waiting for Sarvam configuration" })).toBeVisible();
  expect((await call(page, ws, "GET", "/calls")).items).toEqual([]);

  // Configure Sarvam in the interface. Calling can only be turned on after a successful test.
  await stub(page, { auto_webhook: "interested" });
  await page.getByRole("link", { name: "Set up" }).click();
  const sarvam = page.getByRole("region", { name: "Sarvam voice" });
  for (const [label, value] of [["API key", "sk-stub"], ["Organisation ID", "org"], ["Workspace ID", "wsp"], ["Agent ID", "agent"], ["Agent version", "1"], ["Telephony connection ID", "conn"], ["Agent phone number", "+918040001234"]])
    await sarvam.getByLabel(label).fill(value);
  await sarvam.getByRole("button", { name: "Save" }).click();
  await expect(sarvam.getByRole("button", { name: "Turn calling on" })).toBeDisabled();
  await sarvam.getByRole("button", { name: "Test connection" }).click();
  await expect(sarvam.getByText("The connection works. No call was placed.")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await sarvam.getByRole("button", { name: "Turn calling on" }).click();
  await expect(sarvam.getByText("Calling is on")).toBeVisible();

  // The stub delivers its result webhook twice. One call, one result.
  await page.getByRole("link", { name: "Lead workspace" }).click();
  await expect(step(page, "handover")).toHaveAttribute("data-status", "completed");
  await expect(page.locator('[data-event="call.accepted"]')).toHaveCount(1);
  await expect(page.locator('[data-event="call.completed"]')).toHaveCount(1);

  await page.getByRole("link", { name: "Voice calls" }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
  await expect(page.getByText("+91 ••••• ••210")).toBeVisible();
  await page.getByRole("link", { name: "Rahul Sharma" }).click();
  await expect(page.getByText("I would like to visit the property this weekend.")).toBeVisible();
  await expect(page.getByText("Arrange a site visit").first()).toBeVisible();

  await page.getByRole("link", { name: "Follow-ups" }).click();
  await expect(page.getByText("The customer is strongly interested")).toBeVisible();
  await page.getByRole("button", { name: "Take over" }).click();
  await expect(page.getByRole("button", { name: "Take over" })).toHaveCount(0);
  expect((await call(page, ws, "GET", "/leads")).items[0].owner_id).toBeTruthy();
  expect(consoleErrors(page)).toEqual([]);
});

test("invalid enquiries are explained and never sent", async ({ page }) => {
  const ws = await signIn(page);
  await fillEnquiry(page, { name: "", phone: "123", message: "" });
  await expect(page.getByText("Enter your name")).toBeVisible();
  await expect(page.getByText("Enter a valid phone number")).toBeVisible();
  await expect(page.getByLabel("Full name")).toBeFocused();
  expect((await call(page, ws, "GET", "/leads")).total).toBe(0);
});
