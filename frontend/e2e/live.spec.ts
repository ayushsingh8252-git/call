import { expect, test, type WebSocketRoute } from "@playwright/test";
import { call, signIn } from "./helpers";

test("a dropped connection recovers and replays what it missed", async ({ page }) => {
  let socket: WebSocketRoute | undefined;
  let blocked = false;
  await page.routeWebSocket(/\/api\/events\/ws/, (ws) => {
    if (blocked) return void ws.close();
    socket = ws;
    ws.connectToServer();
  });
  const ws = await signIn(page);
  blocked = true;
  await socket!.close();
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeVisible();
  // Happens while this browser is deaf.
  await page.request.post("/api/enquiries", {
    headers: { "X-Requested-With": "pickup", "X-Workspace-Id": ws.id, "Idempotency-Key": crypto.randomUUID() },
    data: { name: "Priya Patel", email: "priya@example.com", message: "Tell me about villas" },
  });
  blocked = false;
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeHidden();
  await expect(page.locator('[data-event="enquiry.received"]')).toHaveCount(1);
  expect((await call(page, ws, "GET", "/events")).items.length).toBeGreaterThan(1);
});
