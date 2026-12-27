"use client";

import { Pause, Play, RefreshCw, Tag, Trash2, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type ComponentProps } from "react";

import { Dialog } from "@/components/dialog";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";
import type { Watch } from "@/lib/types";

type Action = "check" | "pause" | "resume" | "delete" | "add_tag" | "remove_tag";
type Answer = { done: number; left_out: string[] };

const SHOWN = 3; // of those that were left out
const LISTED = 5; // names in the question before deleting
const MESSAGE_FOR = 10_000;

const count = (n: number) => (n === 1 ? "1 watch" : `${n} watches`);
const some = (all: string[], most: number) => [...all.slice(0, most), ...(all.length > most ? [`And ${all.length - most} more.`] : [])];

function told(action: Action, { done, left_out }: Answer, tag: string): string {
  const what = {
    check: `Checking ${count(done)}.`,
    pause: `Paused ${count(done)}.`,
    resume: `Resumed ${count(done)}.`,
    delete: `Deleted ${count(done)}.`,
    add_tag: `Tagged ${count(done)} with “${tag}”.`,
    remove_tag: `Took “${tag}” away from ${count(done)}.`,
  }[action];
  return [...(done > 0 ? [what] : []), ...some(left_out, SHOWN)].join(" ");
}

type Props = { open: boolean; selected: Watch[]; tags: string[]; onAll: () => void; onDone: () => void };

/**
 * What can be done with the selected watches. It has a place of its own at the end of the list and sticks to
 * the bottom of the window, so that it never covers the last watch. With very large text on a narrow screen,
 * it would fill the window, so there it just stays at the end. Its parent is the container that's measured.
 */
export function SelectionBar({ open, selected, tags, onAll, onDone }: Props) {
  const router = useRouter();
  const tagDialog = useRef<HTMLDialogElement>(null);
  const deleteDialog = useRef<HTMLDialogElement>(null);
  const tagId = useId();
  const [tag, setTag] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string>();
  const none = selected.length === 0 || busy;

  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), MESSAGE_FOR);
    return () => clearTimeout(timer);
  }, [message]);

  async function act(action: Action) {
    setBusy(true);
    setError(undefined);
    setMessage("");
    try {
      const body = { ids: selected.map((watch) => watch.id), action, ...(action.endsWith("tag") && { tag }) };
      const answer = await api<Answer>("/api/watches/many", { method: "POST", body });
      tagDialog.current?.close();
      deleteDialog.current?.close();
      setMessage(told(action, answer, tag.trim()));
      setTag("");
      if (action === "delete") onDone();
    } catch (problem) {
      tagDialog.current?.close();
      deleteDialog.current?.close();
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
      router.refresh();
    }
  }

  return (
    <div className="sticky bottom-[calc(env(safe-area-inset-bottom)+4.25rem)] z-10 grid gap-2 sm:bottom-3 @max-[14rem]:static">
      {/* Always there, or screen readers wouldn't notice a new message. */}
      <p role="status" className="rounded-lg border bg-card px-3 py-2.5 text-sm wrap-anywhere shadow-md empty:hidden">
        {message}
      </p>
      <FormError>{error}</FormError>
      {open && (
        <section aria-label="Selected watches" className="grid gap-1 rounded-xl border bg-card p-1.5 shadow-md sm:flex sm:flex-wrap sm:items-center">
          <div className="flex flex-wrap items-center gap-x-1">
            <p className="min-w-0 flex-1 px-1.5 text-sm font-semibold sm:flex-none">{selected.length} selected</p>
            <Button variant="ghost" className="min-w-11 px-3" onClick={onAll}>
              All
            </Button>
            <Button variant="ghost" className="min-w-11 px-3" onClick={onDone}>
              Done
            </Button>
          </div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(2.75rem,1fr))] gap-0.5 sm:flex sm:flex-wrap">
            <Item icon={RefreshCw} label="Check" disabled={none} onClick={() => act("check")} />
            <Item icon={Pause} label="Pause" disabled={none} onClick={() => act("pause")} />
            <Item icon={Play} label="Resume" disabled={none} onClick={() => act("resume")} />
            <Item icon={Tag} label="Tag" disabled={none} onClick={() => tagDialog.current!.showModal()} />
            <Item icon={Trash2} label="Delete" disabled={none} onClick={() => deleteDialog.current!.showModal()} />
          </div>
        </section>
      )}

      {open && (
        <>
          <Dialog ref={tagDialog} title={`Tag ${count(selected.length)}`}>
            <form
              className="mt-3 grid gap-3"
              onSubmit={(event) => {
                event.preventDefault();
                void act("add_tag");
              }}
            >
              <div className="grid gap-1.5">
                <Label htmlFor={tagId}>Tag</Label>
                <Input id={tagId} value={tag} onChange={(event) => setTag(event.target.value)} list={`${tagId}-known`} maxLength={30} autoComplete="off" required />
                <datalist id={`${tagId}-known`}>
                  {tags.map((known) => (
                    <option key={known} value={known} />
                  ))}
                </datalist>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={busy || !tag.trim()}>
                  Add
                </Button>
                <Button type="button" variant="outline" disabled={busy || !tag.trim()} onClick={() => act("remove_tag")}>
                  Remove
                </Button>
                <Button type="button" variant="ghost" onClick={() => tagDialog.current!.close()}>
                  Cancel
                </Button>
              </div>
            </form>
          </Dialog>

          <Dialog ref={deleteDialog} title={`Delete ${count(selected.length)} and ${selected.length === 1 ? "its" : "their"} history?`}>
            <ul className="mt-2 list-disc pl-5 text-sm wrap-anywhere">
              {some(selected.map((watch) => watch.name), LISTED).map((name, i) => (
                <li key={i}>{name}</li>
              ))}
            </ul>
            <p className="mt-2 text-sm text-muted-foreground">This can&apos;t be undone.</p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => deleteDialog.current!.close()}>
                Keep {selected.length === 1 ? "it" : "them"}
              </Button>
              <Button variant="destructive" disabled={busy} onClick={() => act("delete")}>
                Delete
              </Button>
            </div>
          </Dialog>
        </>
      )}
    </div>
  );
}

function Item({ icon: Icon, label, ...props }: { icon: LucideIcon; label: string } & ComponentProps<"button">) {
  return (
    <Button type="button" variant="ghost" className="min-w-0 flex-col gap-0.5 px-0 py-1.5 text-xs sm:flex-row sm:gap-2 sm:px-3 sm:text-sm" {...props}>
      <Icon aria-hidden="true" />
      {label}
    </Button>
  );
}
