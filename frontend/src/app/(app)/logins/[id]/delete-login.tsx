"use client";

import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useRef } from "react";

import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import { focusHeadingNext } from "@/lib/focus-heading";
import type { Login } from "@/lib/types";

export function DeleteLogin({ login }: { login: Login }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const { busy, error, act } = useAction();
  const remove = () =>
    act(async () => {
      await api(`/api/logins/${login.id}`, { method: "DELETE" });
      focusHeadingNext();
      router.replace("/logins");
    });
  return (
    <>
      <Button variant="outline" onClick={() => dialog.current!.showModal()}>
        <Trash2 aria-hidden="true" />
        Delete
      </Button>
      <dialog
        ref={dialog}
        aria-labelledby={titleId}
        className="m-auto w-[min(24rem,calc(100vw-2rem))] rounded-xl border bg-card p-4 text-card-foreground shadow-xl backdrop:bg-black/50"
      >
        <h2 id={titleId} className="line-clamp-4 font-semibold wrap-anywhere">
          Delete “{login.name}”?
        </h2>
        {login.watches.length > 0 ? (
          <>
            <p className="mt-1 text-sm">These watches will be paused:</p>
            <ul className="mt-1 max-h-40 list-disc overflow-y-auto pl-5 text-sm wrap-anywhere">
              {login.watches.map((watch) => (
                <li key={watch.id}>{watch.name}</li>
              ))}
            </ul>
          </>
        ) : (
          <p className="mt-1 text-sm text-muted-foreground">No watch uses it.</p>
        )}
        <FormError>{error}</FormError>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <Button variant="outline" onClick={() => dialog.current!.close()}>
            Keep it
          </Button>
          <Button variant="destructive" disabled={busy} onClick={remove}>
            Delete
          </Button>
        </div>
      </dialog>
    </>
  );
}
