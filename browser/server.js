// The browser that opens the pages. The checker connects to it with Playwright.
const { chromium } = require("playwright");

const port = Number(process.env.PORT ?? 3000);
const key = process.env.BROWSER_KEY;
if (!key) {
  console.error("BROWSER_KEY is missing. Run make setup.");
  process.exit(1);
}

(async () => {
  // The full Chromium. The one that Playwright starts by default calls itself "HeadlessChrome".
  const channel = "chromium";
  const first = await chromium.launch({ channel });
  const [major] = first.version().split(".");
  await first.close();

  const server = await chromium.launchServer({
    channel,
    host: "0.0.0.0",
    port,
    // The path is a secret. Pages run inside this container and could otherwise take over the browser.
    wsPath: `/${key}`,
    args: [
      // Without a screen it would still say "HeadlessChrome" here, and nowhere else.
      `--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${major}.0.0.0 Safari/537.36`,
      // Frames from other sites stay in the page's own process. In one of their own, they'd miss what
      // is set for the page, and the login browser couldn't type into them.
      "--disable-site-isolation-trials",
    ],
  });
  server.on("close", () => process.exit(1)); // Docker starts it again
  for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => server.close().finally(() => process.exit(0)));
})().catch((error) => {
  // Not the whole error, which could contain the key.
  console.error(`The browser didn't start: ${String(error.message).split("\n")[0].replaceAll(key, "…")}`);
  process.exit(1);
});
