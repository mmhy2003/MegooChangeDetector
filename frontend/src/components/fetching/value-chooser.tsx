import { useId, useMemo, useState } from "react";

import { useDialog } from "@/components/chooser/use-dialog";
import { ValueTree } from "@/components/fetching/value-tree";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { keyOf, placeOf } from "@/lib/answer";
import type { Answer, PathPart, Place } from "@/lib/types";

export const MOST_VALUES = 20;

type Props = {
  answer: Answer;
  paths: PathPart[][]; // what is watched
  again?: string; // the name of a value that couldn't be found. Then only this one is chosen
  onToggle: (place: Place) => void;
  onClose: () => void;
};

/** Fills the window with the answer, to tick what to watch. */
export function ValueChooser({ answer, paths, again, onToggle, onClose }: Props) {
  const id = useId();
  const dialog = useDialog(onClose);
  const [search, setSearch] = useState("");
  const chosen = useMemo(() => new Set(paths.map((path) => placeOf(answer, path)).flatMap((place) => (place ? [keyOf(place)] : []))), [answer, paths]);
  const isFull = !again && paths.length >= MOST_VALUES;
  const close = () => dialog.current?.close();
  return (
    <dialog ref={dialog} aria-labelledby={id} className="fixed inset-0 m-0 size-full max-h-none max-w-none flex-col bg-background text-foreground open:flex">
      <header className="flex items-center gap-2 border-b px-3 pt-[max(env(safe-area-inset-top),0.5rem)] pb-2 sm:px-4">
        <h1 id={id} className="min-w-0 flex-1 font-bold tracking-tight wrap-anywhere">
          {again ? `Choose “${again}” again` : "Choose values"}
        </h1>
        <Button type="button" onClick={close} className="max-sm:px-3">
          Done
        </Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 pt-3 pb-[max(env(safe-area-inset-bottom),1rem)] sm:px-4">
        <div className="mx-auto grid max-w-3xl grid-cols-[minmax(0,1fr)] gap-3">
          <Input type="search" aria-label="Search names and values" placeholder="Search names and values" value={search} onChange={(event) => setSearch(event.target.value)} autoComplete="off" spellCheck={false} />
          <p role="status" className="text-sm text-muted-foreground">
            {isFull ? `A watch can have at most ${MOST_VALUES} values. For more, add another one.` : again ? "Tick where it is now." : chosen.size === 0 ? "Tick what to watch." : `${chosen.size} chosen`}
          </p>
          <ValueTree
            answer={answer}
            search={search}
            chosen={chosen}
            isFull={isFull}
            onToggle={(place) => {
              onToggle(place);
              if (again) close();
            }}
          />
        </div>
      </div>
    </dialog>
  );
}
