import { defineConfig, devices } from "@playwright/test";

// Runs the real backend (SQLite, stub extractor: no API key) and the Next.js app on their
// own ports, so an ordinary dev setup on 8000/3000 can keep running alongside.
const API_PORT = 8010;
const WEB_PORT = 3010;
const CASELAW_PORT = 8011;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // Stands in for Find Case Law, with one invented judgment, so tests never call the real site.
      command: `python3 -m http.server ${CASELAW_PORT} --directory e2e/fixtures/caselaw`,
      url: `http://localhost:${CASELAW_PORT}/ewhc/comm/2099/1/data.xml`,
      reuseExistingServer: false,
    },
    {
      command: `rm -f e2e.db && .venv/bin/uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://localhost:${API_PORT}/health`,
      env: {
        DATABASE_URL: "sqlite:///./e2e.db",
        LLM_PROVIDER: "stub",
        CASELAW_URL: `http://localhost:${CASELAW_PORT}`,
        CORS_ORIGINS: `["http://localhost:${WEB_PORT}"]`,
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npx next dev --port ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}`,
      env: { NEXT_PUBLIC_API_URL: `http://localhost:${API_PORT}`, NEXT_DIST_DIR: ".next-e2e" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
