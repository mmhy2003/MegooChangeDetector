import { Models } from "@/app/(app)/settings/ai/models";
import { serverApi } from "@/lib/server-api";
import type { AiModel } from "@/lib/types";

export async function Ai() {
  const models = await serverApi<AiModel[]>("/api/ai/models");
  if (!models) return null; // signed out just now
  return (
    <>
      <p className="text-sm text-muted-foreground">
        Describe in your own words what matters on a page. AI finds it, leaves out the rest, and says in one sentence what
        changed. It hasn&apos;t been tried with real hosted models yet.
      </p>
      <Models models={models} />
    </>
  );
}
