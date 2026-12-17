import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  use: { baseURL: "http://localhost:5301" },
  // Source: https://playwright.dev/docs/test-webserver#multiple-web-servers
  webServer: [
    {
      command: "python -m uvicorn app.main:app --port 8301",
      cwd: "../backend",
      url: "http://localhost:8301/api/health",
    },
    {
      command: "npm run dev",
      url: "http://localhost:5301",
    },
  ],
});
