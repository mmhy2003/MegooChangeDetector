import { defineConfig } from "@playwright/test";

// Runs on Caddy's own network, so this is the app as its user sees it. "localhost" also counts as a
// secure address, which service workers need. http://caddy is the same app from "another device".
export default defineConfig({
  testDir: "tests",
  reporter: [["dot"]],
  timeout: 20_000,
  forbidOnly: true,
  use: { baseURL: "http://localhost", trace: "off" },
  projects: [
    // One at a time: these tests change the account.
    { name: "flows", testMatch: /(stack|account|install)\.spec\.ts/, workers: 1, use: { viewport: { width: 390, height: 844 } } },
  ],
});
