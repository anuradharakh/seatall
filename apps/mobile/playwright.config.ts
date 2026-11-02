// Browser end-to-end tests (docs/READINESS_PLAN.md, layer L3): the real web app against the real local API.
// Start them first (make api, make booking, make web), then `make e2e`. The tests make their own "E2E …" data
// (apps/api/scripts/e2e_seed.py) and remove it afterwards; no agent and no Gemini are involved.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,          // one shared database: the flows run one after another
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  globalSetup: "./e2e/global-setup.ts",
  globalTeardown: "./e2e/global-teardown.ts",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:19006",
    viewport: { width: 390, height: 844 },          // a phone, as the app is designed
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } } }],
});
