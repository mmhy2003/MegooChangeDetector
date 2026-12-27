"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";

import { PagePicture } from "@/components/chooser/page-picture";
import { Panel, type Selected } from "@/components/chooser/panel";
import { Button } from "@/components/ui/button";
import { larger, likely, smaller, suggestName } from "@/lib/picking";
import { choicesFor, EVERY_CHANGE, isSame, kindOf, pointOf, type Kind } from "@/lib/rules";
import type { Preview, Rule } from "@/lib/types";

/** What was chosen, as the form keeps it. */
export type Chosen = Rule & { selector: string | null; text: string; name: string | null; kind: Kind | null };
/** What is being watched already. */
export type Watched = Rule & { key: string; name: string; selector: string | null; kind: Kind | null };

type Props = {
  preview: Preview;
  watched: Watched[];
  again?: Watched; // couldn't be found, and is picked again
  message?: string; // from AI, why the user has to choose
  onAdd: (chosen: Chosen) => void;
  onChange: (key: string, rule: Rule) => void;
  onRemove: (key: string) => void;
  onClose: () => void;
};

/** Fills the window with the page, to tap on what to watch. */
export function Chooser({ preview, watched, again, message, onAdd, onChange, onRemove, onClose }: Props) {
  const { elements } = preview;
  const titleId = useId();
  const dialog = useDialog(onClose);
  const close = () => dialog.current?.close();
  const [tapped, setTapped] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | "page" | null>(null);
  const [rule, setRule] = useState<Rule>(EVERY_CHANGE);
  const [changing, setChanging] = useState<Watched>(); // one that's being watched already
  const [folded, setFolded] = useState(false); // on narrow screens, to see more of the page
  const [done, setDone] = useState<string>(); // what has just happened to the list
  const shown = useMemo(() => likely(elements), [elements]);

  /** `from`: what it was before Smaller or Larger, so that going back is possible. */
  function choose(index: number | "page" | null, from?: number) {
    setPicked(index);
    setTapped(typeof index === "number" ? (from ?? index) : null);
    setChanging(undefined);
    setFolded(false);
    setDone(undefined);
    if (index === null) return;
    const element = index === "page" ? null : elements[index];
    const [usual] = choicesFor(kindOf(element), element?.text);
    setRule({ rule: usual, wanted: null, point: element && pointOf(element) });
  }

  const index = typeof picked === "number" ? picked : null;
  const element = index === null ? null : elements[index];
  const outer = index === null ? null : larger(elements, index);
  const inner = index === null || tapped === null ? null : smaller(elements, index, tapped);

  let selected: Selected | null = null;
  if (picked !== null) {
    const kind = kindOf(element);
    selected = { kind, element, choices: choicesFor(kind, element?.text) };
  } else if (changing) {
    selected = { kind: changing.kind, element: null, choices: choicesFor(changing.kind) };
  }
  // A choice made elsewhere may not be one of the usual ones for what's selected.
  if (selected && !selected.choices.includes(rule.rule)) selected.choices = [...selected.choices, rule.rule];

  const selector = element?.selector ?? null;
  const isDouble = picked !== null && watched.some((other) => other.key !== changing?.key && other.selector === selector && isSame(other, rule));

  function save() {
    let what = "Added.";
    if (changing) {
      onChange(changing.key, rule);
      what = `Changed “${changing.name}”.`;
    } else if (picked !== null) {
      const name = (index === null ? "Whole page" : suggestName(elements, index)) ?? (element?.label.slice(0, 40) || null);
      onAdd({ selector, text: element?.text ?? "", name, kind: kindOf(element), ...rule });
      if (name) what = `Added “${name}”.`;
    }
    choose(null);
    setDone(what);
    if (again) close();
  }

  function change(area: Watched) {
    const place = area.selector === null ? "page" : elements.findIndex((e) => e.selector === area.selector);
    choose(place === -1 ? null : place);
    setChanging(area);
    setRule({ rule: area.rule, wanted: area.wanted, point: area.point });
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      className="fixed inset-0 m-0 size-full max-h-none max-w-none flex-col bg-background text-foreground open:flex"
    >
      <header className="flex items-center gap-3 border-b px-3 pt-[max(env(safe-area-inset-top),0.5rem)] pb-2 sm:px-4">
        <div className="min-w-0 flex-1">
          <h1 id={titleId} className="font-bold tracking-tight">
            Choose what to watch
          </h1>
          <p className="truncate text-sm text-muted-foreground max-sm:hidden" dir="ltr">
            {preview.url}
          </p>
        </div>
        <Button type="button" onClick={close}>
          Done
        </Button>
      </header>
      <div className="grid min-h-0 flex-1 grid-rows-[minmax(5.5rem,1fr)_auto] beside:grid-cols-[minmax(0,1fr)_20rem] beside:grid-rows-[minmax(0,1fr)]">
        <PagePicture
          preview={preview}
          picked={element?.box ?? null}
          watched={elements.filter((e) => watched.some((area) => area.selector === e.selector)).map((e) => e.box)}
          likely={shown.map((i) => elements[i].box)}
          onTap={choose}
        />
        <Panel
          preview={preview}
          selected={selected}
          rule={rule}
          onRule={setRule}
          watched={watched}
          again={again}
          message={message}
          saving={changing !== undefined}
          done={done}
          isDouble={isDouble}
          likely={shown}
          picked={index}
          folded={folded}
          onFold={setFolded}
          // What is being changed stays the same part.
          onSmaller={inner === null || changing ? undefined : () => choose(inner, tapped!)}
          onLarger={outer === null || changing ? undefined : () => choose(outer, tapped!)}
          onPick={choose}
          onSave={save}
          onChange={change}
          onRemove={(key) => {
            if (key === changing?.key) choose(null);
            setDone(`Removed “${watched.find((area) => area.key === key)!.name}”.`);
            onRemove(key);
          }}
        />
      </div>
    </dialog>
  );
}

/** A dialog that is open for as long as it's there. Escape and going back close it, and nothing else on the way. */
function useDialog(onClose: () => void) {
  const dialog = useRef<HTMLDialogElement>(null);
  const latest = useRef(onClose);
  useEffect(() => void (latest.current = onClose));
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    // Going back should lead to the form, and not away from it.
    window.history.pushState(null, "");
    let wentBack = false;
    const goBack = () => {
      wentBack = true;
      element.close();
    };
    const closed = () => {
      if (!wentBack) {
        window.removeEventListener("popstate", goBack);
        window.history.back();
      }
      latest.current();
    };
    window.addEventListener("popstate", goBack);
    element.addEventListener("close", closed);
    return () => {
      window.removeEventListener("popstate", goBack);
      element.removeEventListener("close", closed);
    };
  }, []);
  return dialog;
}
