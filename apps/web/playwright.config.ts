import { defineConfig } from "@playwright/test";

const database = process.env.P05_TEST_DATABASE_URL;
if (!database) throw new Error("Set P05_TEST_DATABASE_URL to a seeded disposable PostgreSQL database.");
const backendPort = process.env.P05_BACKEND_PORT ?? "18220";
const webPort = process.env.P05_WEB_PORT ?? "3120";
const backend = "http://127.0.0.1:" + backendPort;
const web = "http://127.0.0.1:" + webPort;
const live = process.env.P05_LIVE_PROVIDER === "1";

export default defineConfig({
  testDir: "./e2e",
  testMatch: live ? "live.spec.ts" : ["journeys.spec.ts", "bonus.spec.ts"],
  workers: 1,
  retries: 0,
  timeout: 100_000,
  outputDir: "../../.local/p05-browser-results",
  reporter: "list",
  use: {
    baseURL: web,
    browserName: "chromium",
    channel: process.env.P05_CHROME_CHANNEL || undefined,
    trace: "off",
    screenshot: "off",
    video: "off",
    viewport: { width: 1440, height: 940 },
  },
  webServer: [
    {
      command: process.env.P05_PYTHON_COMMAND ?? "uv run --locked python -m tests.browser_fixture",
      cwd: "../server",
      url: backend + "/api/ready",
      timeout: 90_000,
      env: { DATABASE_URL: database, P05_BROWSER_FIXTURE: "1", P05_BACKEND_PORT: backendPort,
        P05_LIVE_PROVIDER: live ? "1" : "0" },
    },
    {
      command: "npm run start -- --port " + webPort,
      url: web,
      timeout: 90_000,
      env: {
        TWIGGY_BACKEND_ORIGIN: backend,
        TWIGGY_WEB_ORIGIN: web,
        TWIGGY_SUPABASE_URL: backend,
        TWIGGY_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_browser_fixture_only",
      },
    },
  ],
});
