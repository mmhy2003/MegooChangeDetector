"use client";

import { Copy, Pause, Play, RefreshCw, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useRef, useState } from "react";

import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { focusHeadingNext } from "@/lib/focus-heading";
import type { Watch } from "@/lib/types";

export function WatchActions({ watch }: { watch: Watch }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const address = `/api/watches/${watch.id}`;

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await work();
      router.refresh();
    } catch (problem) {
      dialog.current?.close();
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }
  const post = (action: string) => act(() => api(`${address}/${action}`, { method: "POST" }));

  return (
    <>
      <Button disabled={busy || watch.paused || watch.checking || (watch.login !== null && watch.login.state !== "ready")} onClick={() => post("check")}>
        <RefreshCw aria-hidden="true" />
        Check now
      </Button>
      <Button variant="outline" disabled={busy} onClick={() => post(watch.paused ? "resume" : "pause")}>
        {watch.paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
        {watch.paused ? "Resume" : "Pause"}
      </Button>
      <Button
        variant="outline"
        disabled={busy}
        onClick={() =>
          act(async () => {
            const copy = await api<Watch>(`${address}/duplicate`, { method: "POST" });
            router.push(`/watches/${copy.id}`);
          })
        }
      >
        <Copy aria-hidden="true" />
        Duplicate
      </Button>
      <Button variant="outline" disabled={busy} onClick={() => dialog.current!.showModal()}>
        <Trash2 aria-hidden="true" />
        Delete
      </Button>
      {error && (
        <div className="order-last col-span-full">
          <FormError>{error}</FormError>
        </div>
      )}
      <dialog
        ref={dialog}
        aria-labelledby={titleId}
        className="m-auto w-[min(24rem,calc(100vw-2rem))] rounded-xl border bg-card p-4 text-card-foreground shadow-xl backdrop:bg-black/50"
      >
        <h2 id={titleId} className="line-clamp-4 font-semibold wrap-anywhere">
          Delete “{watch.name}” and its history?
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">This can&apos;t be undone.</p>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <Button variant="outline" onClick={() => dialog.current!.close()}>
            Keep it
          </Button>
          <Button
            variant="destructive"
            disabled={busy}
            onClick={() =>
              act(async () => {
                await api(address, { method: "DELETE" });
                focusHeadingNext();
                router.replace("/watches");
              })
            }
          >
            Delete
          </Button>
        </div>
      </dialog>
    </>
  );
}
