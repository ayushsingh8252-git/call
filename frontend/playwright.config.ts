import { defineConfig, devices } from "@playwright/test";

/** Real browser, web app, API, worker and Postgres. Only Gemini and Sarvam are stubs. Needs `npm run build` first. */
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: true,
  workers: Number(process.env.PW_WORKERS ?? 1),
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3100", trace: process.env.PW_TRACE ? "on" : "off", screenshot: "only-on-failure", timezoneId: "Asia/Kolkata", ...devices["Desktop Chrome"], channel: process.env.PW_CHANNEL, viewport: { width: 1440, height: 1000 } },
  webServer: [
    { command: "uv run --no-sync python -m devtools.e2e_server", cwd: "../backend", url: "http://127.0.0.1:8100/readyz", timeout: 120_000, reuseExistingServer: !process.env.CI },
    { command: "node e2e/web.mjs", url: "http://localhost:3100/", timeout: 30_000, reuseExistingServer: !process.env.CI },
  ],
});
