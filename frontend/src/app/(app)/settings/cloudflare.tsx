import { serverApi } from "@/lib/server-api";
import type { CloudflareState } from "@/lib/types";

/** What the app can do when a site asks for Cloudflare's check. */
export async function Cloudflare() {
  const found = await serverApi<CloudflareState>("/api/cloudflare");
  if (!found) return null; // signed out just now
  return (
    <section aria-labelledby="cloudflare" className="grid gap-1.5 text-sm">
      <h2 id="cloudflare" className="text-base font-semibold">
        Cloudflare
      </h2>
      <p className="text-muted-foreground">
        Some sites check whether visitors are people. FlareSolverr can pass some of these checks, but not all. It hasn&apos;t
        been tried with real sites yet.
      </p>
      {found.state === "ready" && <p className="font-medium">FlareSolverr is on.</p>}
      {found.state === "off" && (
        <p>
          It&apos;s off. To turn it on, set <code className="wrap-anywhere">COMPOSE_PROFILES=cloudflare</code> in <code>.env</code> on the server, and run{" "}
          <code>make up</code>. It needs a download of 1 GB, and up to 600 MB of memory while it&apos;s working.
        </p>
      )}
      {found.state === "not_answering" && (
        <p className="font-medium text-attention">
          It&apos;s on, but it isn&apos;t answering. Look at <code>make logs</code> on the server.
        </p>
      )}
    </section>
  );
}
