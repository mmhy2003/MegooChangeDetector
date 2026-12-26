import { defineConfig } from "@playwright/test";

import { SIGNED_IN, SIZES } from "./sizes.ts";

// Runs on Caddy's own network, so this is the app as its user sees it. "localhost" also counts as a
// secure address, which service workers need. http://caddy is the same app from "another device".
export default defineConfig({
  testDir: "tests",
  reporter: [["dot"]],
  timeout: 20_000,
  expect: { timeout: 7_000 },
  forbidOnly: true,
  fullyParallel: true,
  workers: 12,
  use: { baseURL: "http://localhost" },
  projects: process.env.API_DOWN
    ? [{ name: "api-down", testMatch: "api-down.spec.ts" }]
    : [
        // Side by side: these only look.
        { name: "new-installation", testMatch: "new-installation.setup.ts" },
        { name: "setup-screen", testMatch: "setup-screen.spec.ts", dependencies: ["new-installation"] },
        // One at a time: these tests change the account.
        { name: "flows", dependencies: ["setup-screen"], testMatch: /(stack|account|install)\.spec\.ts/, fullyParallel: false, workers: 1, use: { viewport: SIZES["390"] } },
        { name: "signed-in", testMatch: "signed-in.setup.ts", dependencies: ["flows"] },
        // Side by side again.
        ...Object.entries(SIZES).map(([name, viewport]) => ({
          name,
          testMatch: "layout.spec.ts",
          dependencies: ["signed-in"],
          use: { viewport, storageState: SIGNED_IN },
        })),
      ],
});
