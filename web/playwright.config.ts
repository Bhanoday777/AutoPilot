import { defineConfig, devices } from "@playwright/test";

// e2e runs against the Vite dev server with every /api call mocked (see e2e/mock-api.ts);
// the demo smoke test serves the built demo with `vite preview`.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  reporter: [["list"]],
  use: { trace: "retain-on-failure" },
  projects: [
    { name: "live", testIgnore: /demo\.spec/, use: { ...devices["Desktop Chrome"], baseURL: "http://localhost:5173" } },
    { name: "demo", testMatch: /demo\.spec/, use: { ...devices["Desktop Chrome"], baseURL: "http://localhost:4173" } },
  ],
  webServer: [
    { command: "npm run dev", url: "http://localhost:5173", reuseExistingServer: true, timeout: 60_000 },
    {
      command: "npx vite build --mode demo && npx vite preview --mode demo --port 4173 --strictPort",
      url: "http://localhost:4173", reuseExistingServer: true, timeout: 120_000,
    },
  ],
});
