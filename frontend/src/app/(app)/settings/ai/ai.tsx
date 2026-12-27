import { Models } from "@/app/(app)/settings/ai/models";
import { serverApi } from "@/lib/server-api";
import type { AiModel } from "@/lib/types";

/** The part of Settings about AI. The home screen leads here. */
export async function Ai() {
  const models = await serverApi<AiModel[]>("/api/ai/models");
  if (!models) return null; // signed out just now
  return (
    <section aria-labelledby="ai" className="grid gap-3">
      <div className="grid gap-1">
        <h2 id="ai" className="scroll-mt-4 font-semibold">
          AI
        </h2>
        <p className="text-sm text-muted-foreground">
          Describe in your own words what matters on a page. AI finds it, leaves out the rest, and says in one sentence what
          changed. It hasn&apos;t been tried with real hosted models yet.
        </p>
      </div>
      <Models models={models} />
    </section>
  );
}
