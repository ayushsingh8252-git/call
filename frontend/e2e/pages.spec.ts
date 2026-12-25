import { expect, test } from "@playwright/test";
import { call, consoleErrors, fillEnquiry, signIn, watchConsole } from "./helpers";

const PAGES = [["overview", "Overview"], ["leads", "All leads"], ["activity", "AI activity"], ["calls", "Voice calls"], ["follow-ups", "Follow-ups"], ["integrations", "Integrations"], ["settings", "Settings"]];

for (const [width, height] of [[390, 844], [820, 1180], [1280, 800]]) {
  test(`every page works empty and with data at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const ws = await signIn(page);
    await expect(page.getByText("No mailbox connected")).toBeVisible();
    await expect(page.getByText("Watching both sources")).toBeVisible();
    const check = async (state: string) => {
      for (const [path, title] of [["workspace", "Lead workspace"], ...PAGES]) {
        await page.goto(`/${path}`);
        await expect(page.getByRole("heading", { level: 1, name: title })).toBeAttached();
        await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0);
        const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(extra, `${path} scrolls sideways (${state})`).toBeLessThanOrEqual(0);
      }
    };
    await check("empty");
    await call(page, ws, "PUT", "/integrations/ai/gemini", { api_key: "stub-key-123456" });
    await page.goto("/workspace");
    await fillEnquiry(page, {}, false);
    await expect(page.locator('[data-event="handover.created"]')).toBeVisible();
    await check("with data");
    expect(consoleErrors(page)).toEqual([]);
  });
}

test("the menu opens on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "All leads" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "All leads" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Settings" })).toBeHidden();
});

test("a new visitor goes from the home page into the app without signing in", async ({ page }) => {
  watchConsole(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Never lose a lead");
  await page.getByRole("main").getByRole("link", { name: "Open Pickup" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  expect((await page.request.get("/login")).status()).toBe(404);
  expect(consoleErrors(page)).toEqual([]);
});

for (const width of [390, 1440]) {
  test(`the home page responds to the visitor at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    watchConsole(page);
    // The test server has no shared AI key, so its answer is played here. backend/tests/test_ai.py covers the real endpoint.
    await page.route("**/api/playground", (route) => route.fulfill({ json: {
      details: { name: null, phone: null, service: "2BHK", budget: "around ₹45 lakh", location: "Vadodara", timeline: null },
      category: "sales_enquiry", reason: "Wants a flat", provider: "gemini", latency_ms: 2100,
      analysis: { temperature: "HOT", action: "CALL_IF_ELIGIBLE", confidence: 0.92, summary: "Wants a 2BHK", missing_information: ["Moving date"], call_brief: "Ask about timing", notes: [] },
    } }));
    await page.goto("/");
    const example = page.getByRole("region", { name: "Example of Pickup at work" });
    await expect(example.getByText("On the call")).toBeVisible();
    await example.getByRole("button", { name: /Dev Malhotra/ }).click();
    await expect(example.getByText("Needs review")).toBeVisible();
    await expect(example.getByText("Pickup did not call Dev.")).toBeVisible();
    await example.getByRole("button", { name: "Pause the example" }).click();
    await expect(example.getByRole("button", { name: "Play the example" })).toBeVisible();

    const box = page.getByRole("region", { name: "Try it on a real message" });
    await box.getByLabel("Customer message").fill("I am looking for a 2BHK in Vadodara. My budget is around ₹45 lakh.");
    await box.getByRole("button", { name: "Read this message" }).click();
    await expect(box.getByText("Hot", { exact: true })).toBeVisible();
    await expect(box.locator("mark")).toHaveCount(3);

    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    expect(consoleErrors(page)).toEqual([]);
  });
}

test("Ctrl K jumps between pages, and the board moves a lead by dragging", async ({ page }) => {
  const ws = await signIn(page);
  await call(page, ws, "PUT", "/integrations/ai/gemini", { api_key: "stub-key-123456" });
  await fillEnquiry(page, {}, false);
  await expect(page.locator('[data-event="handover.created"]')).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.keyboard.type("all leads");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "All leads" })).toBeVisible();
  await page.getByRole("button", { name: "Board" }).click();
  // Moved by hand, because dragTo scrolls the board between picking the card up and moving it.
  const won = page.getByRole("region", { name: "Won" });
  await won.scrollIntoViewIfNeeded();
  await page.locator('[draggable="true"]').getByText("Rahul Sharma").locator("..").hover({ position: { x: 60, y: 32 } });
  await page.mouse.down();
  await won.hover();
  await won.hover();
  await page.mouse.up();
  await expect.poll(async () => (await call(page, ws, "GET", "/leads")).items[0].status).toBe("won");
});
