import { defineConfig, type Project } from "@playwright/test";

import { SIGNED_IN, SIZES } from "./sizes.ts";

/** Tests that change the account or its watches, one at a time. */
const flows = (tests: RegExp): Project => ({
  name: "flows",
  testMatch: tests,
  fullyParallel: false,
  workers: 1,
  use: { viewport: SIZES["390"] },
});

// scripts/test.sh runs each group on an installation of its own.
const GROUPS: Record<string, Project[]> = {
  account: [
    // Side by side: these only look.
    { name: "new-installation", testMatch: "new-installation.setup.ts" },
    { name: "setup-screen", testMatch: "setup-screen.spec.ts", dependencies: ["new-installation"] },
    { ...flows(/(stack|account|install)\.spec\.ts/), dependencies: ["setup-screen"] },
    { name: "signed-in", testMatch: "signed-in.setup.ts", dependencies: ["flows"] },
    ...Object.entries(SIZES).map(([name, viewport]) => ({
      name,
      testMatch: "layout.spec.ts",
      dependencies: ["signed-in"],
      use: { viewport, storageState: SIGNED_IN },
    })),
  ],
  watching: [flows(/(watching|choosing)\.spec\.ts/)],
  ready: [flows(/ready\.spec\.ts/)],
  pictures: [flows(/pictures\.spec\.ts/)],
  watches: [flows(/(watches|cloudflare-off)\.spec\.ts/)],
  // The only group with FlareSolverr.
  cloudflare: [flows(/cloudflare\.spec\.ts/)],
  api: [flows(/(api|api-media)\.spec\.ts/)],
  "api-no-browser": [flows(/api-no-browser\.spec\.ts/)],
  changes: [flows(/changes\.spec\.ts/)],
  alerts: [flows(/alerts\.spec\.ts/)],
  ai: [flows(/\/ai\.spec\.ts/)],
  logins: [flows(/logins\.spec\.ts/)],
  screens: [
    { name: "fill", testMatch: "every-screen.setup.ts", use: { viewport: SIZES["390"] } },
    { name: "screens", testMatch: "every-screen.spec.ts", dependencies: ["fill"], use: { viewport: SIZES["390"] } },
    { name: "acting", testMatch: "after-acting.spec.ts", dependencies: ["screens"], use: { viewport: SIZES["390"] } },
  ],
  "api-down": [{ name: "api-down", testMatch: "api-down.spec.ts" }],
};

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
  projects: GROUPS[process.env.GROUP ?? "account"],
});
