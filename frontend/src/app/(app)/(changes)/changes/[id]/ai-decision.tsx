"use client";

import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import type { Change } from "@/lib/types";

/** What the user asked for, what AI made of it, and a way to say that it was wrong. */
export function AiDecision({ change }: { change: Change }) {
  const { busy, error, act } = useAction();
  const { verdict, wish, reason, feedback } = change;
  if (verdict === "none") return null;
  const say = (feedback: Change["feedback"]) => act(() => api(`/api/changes/${change.id}/feedback`, { method: "PUT", body: { feedback } }));
  return (
    <section aria-label="AI" className="grid gap-2 text-sm">
      {wish && (
        <p className="wrap-anywhere text-muted-foreground">
          You asked to hear when: <span dir="auto">{wish}</span>
        </p>
      )}
      {verdict === "waiting" && <p role="status">AI is looking at this change.</p>}
      {verdict === "failed" && <p>AI couldn&apos;t look at this one, so you were told.</p>}
      {wish && reason && (
        <p className="wrap-anywhere">
          <span className="font-medium">{verdict === "ignored" ? "AI ignored it: " : "AI says: "}</span>
          <span dir="auto">{reason}</span>
        </p>
      )}
      {change.can_correct && (
        <div className="flex flex-wrap items-center gap-2">
          {feedback ? (
            <>
              <p role="status">AI will remember that.</p>
              <Button variant="ghost" disabled={busy} onClick={() => say(null)}>
                Undo
              </Button>
            </>
          ) : verdict === "ignored" ? (
            <Button variant="outline" disabled={busy} onClick={() => say("should_have_told")}>
              Should have told me
            </Button>
          ) : (
            <Button variant="outline" disabled={busy} onClick={() => say("not_useful")}>
              Not useful
            </Button>
          )}
        </div>
      )}
      <FormError>{error}</FormError>
    </section>
  );
}
