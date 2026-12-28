"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";

import { PagePicture } from "@/components/chooser/page-picture";
import { describe, Panel, type Selected } from "@/components/chooser/panel";
import { ReadyPanel } from "@/components/chooser/ready-panel";
import type { LivePage } from "@/components/chooser/use-preview";
import { Button } from "@/components/ui/button";
import { overlaps, TALLEST } from "@/lib/box";
import { larger, likely, smaller, suggestName } from "@/lib/picking";
import { choicesFor, EVERY_CHANGE, isSame, kindOf, pointOf, withRule, type Kind } from "@/lib/rules";
import type { Box, PageElement, Preview, Rule } from "@/lib/types";

/** What was chosen, as the form keeps it. */
export type Chosen = Rule & { selector: string | null; box: Box | null; text: string; name: string | null; kind: Kind | null };
/** What is being watched already. */
export type Watched = Rule & { key: string; name: string; selector: string | null; box: Box | null; kind: Kind | null };

type Props = {
  preview: Preview;
  live: LivePage;
  signedIn: boolean; // the page is shown as someone sees it who is signed in
  getReady: boolean; // starts there
  watched: Watched[];
  again?: Watched; // couldn't be found, and is picked again
  message?: string; // from AI, why the user has to choose
  onAdd: (chosen: Chosen) => void;
  onChange: (key: string, changed: Rule & { box?: Box }) => void;
  onRemove: (key: string) => void;
  onClose: () => void;
};

const TOO_TALL = "This is too tall to compare as a picture. Draw a box instead.";
const MOVES = "This moves by itself, so it can't be compared. Hide the moving part under “Get it ready”, or choose something else.";
const A_BOX = withRule(EVERY_CHANGE, "looks");

/** Fills the window with the page, to get it ready and to tap on what to watch. */
export function Chooser({ preview, live, signedIn, getReady, watched, again, message, onAdd, onChange, onRemove, onClose }: Props) {
  const { elements } = preview;
  const titleId = useId();
  const dialog = useDialog(() => {
    live.close();
    onClose();
  });
  const close = () => dialog.current?.close();
  const [isReadying, setIsReadying] = useState(getReady || preview.covered || preview.step_problem !== null);
  const selection = useSelection(elements);
  const [rule, setRule] = useState<Rule>(again?.box ? A_BOX : EVERY_CHANGE);
  const [isDrawing, setIsDrawing] = useState(Boolean(again?.box));
  const [box, setBox] = useState<Box | null>(null);
  const [changing, setChanging] = useState<Watched>(); // one that's being watched already
  const [folded, setFolded] = useState(false); // on narrow screens, to see more of the page
  const [done, setDone] = useState<string>(); // what has just happened to the list
  const shown = useMemo(() => likely(elements), [elements]);

  // Getting it ready
  const hiding = useSelection(elements);
  const [isHiding, setIsHiding] = useState(false);
  const [tapped, setTapped] = useState<{ x: number; y: number }>();
  const [understood, setUnderstood] = useState(!signedIn);
  const [waiting, setWaiting] = useState<{ x: number; y: number }>(); // a tap, until they've said so

  const { open } = live;
  const opened = useRef(false);
  useEffect(() => {
    if (!isReadying || opened.current) return;
    opened.current = true;
    if (preview.live === null) open();
  }, [isReadying, preview.live, open]);

  function switchTo(readying: boolean) {
    setIsReadying(readying);
    setIsHiding(false);
    setWaiting(undefined);
    setFolded(false);
    if (readying && opened.current && preview.live === null) open(); // it has closed meanwhile
  }

  function tap(x: number, y: number) {
    if (preview.live !== "open" || live.busy) return;
    if (!understood) {
      setWaiting({ x, y });
      setFolded(false);
      return;
    }
    setTapped({ x, y });
    live.act({ do: "tap", x, y });
  }

  // Choosing

  /** `from`: what it was before Smaller or Larger, so that going back is possible. */
  function choose(index: number | "page" | null, from?: number) {
    selection.set(index, from);
    setChanging(undefined);
    setIsDrawing(false);
    setFolded(false);
    setDone(undefined);
    if (index === null) return;
    const element = index === "page" ? null : elements[index];
    const [usual] = choicesFor(kindOf(element), element?.text);
    setRule({ rule: usual, wanted: null, point: element && pointOf(element) });
  }

  function draw(from: Box | null = null) {
    choose(null);
    setIsDrawing(true);
    setBox(from);
    setRule(A_BOX);
    setFolded(true); // on a narrow screen, so that there's room for it
  }

  const { index, isPage } = selection;
  const element = index === null ? null : elements[index];
  const isBox = isDrawing && box !== null;
  const isPicked = element !== null || isPage || isBox;

  let selected: Selected | null = null;
  if (isBox) {
    selected = { kind: "box", element: null, choices: choicesFor("box"), box };
  } else if (isPicked) {
    const kind = kindOf(element);
    const isTooTall = element !== null && element.box[3] > TALLEST && choicesFor(kind).includes("looks");
    selected = { kind, element, choices: choicesFor(kind, element?.text).filter((code) => code !== "looks" || !isTooTall), hint: isTooTall ? TOO_TALL : undefined };
  } else if (changing) {
    selected = { kind: changing.kind, element: null, choices: choicesFor(changing.kind) };
  }
  // A choice made elsewhere may not be one of the usual ones for what's selected.
  if (selected && !selected.choices.includes(rule.rule)) selected.choices = [...selected.choices, rule.rule];
  const place = isBox ? box : element?.box;
  if (selected && place && rule.rule === "looks" && preview.moving.some((moving) => overlaps(moving, place))) selected.hint = MOVES;

  const selector = element?.selector ?? null;
  const isDouble = isPicked && watched.some((other) => other.key !== changing?.key && other.selector === selector && String(other.box) === String(isBox ? box : null) && isSame(other, rule));

  function save() {
    let what = "Added.";
    if (changing) {
      onChange(changing.key, isBox ? { ...rule, box } : rule);
      what = `Changed “${changing.name}”.`;
    } else if (isBox) {
      onAdd({ selector: null, box, text: "", name: "Box", kind: "box", ...rule });
      what = "Added the box.";
    } else if (isPicked) {
      const name = (index === null ? "Whole page" : suggestName(elements, index)) ?? (element?.label.slice(0, 40) || null);
      onAdd({ selector, box: null, text: element?.text ?? "", name, kind: kindOf(element), ...rule });
      if (name) what = `Added “${name}”.`;
    }
    choose(null);
    setDone(what);
    if (again) close();
  }

  function change(area: Watched) {
    if (area.box) {
      draw(area.box);
      setChanging(area);
      setRule({ rule: area.rule, wanted: area.wanted, point: area.point });
      return;
    }
    const place = area.selector === null ? "page" : elements.findIndex((e) => e.selector === area.selector);
    choose(place === -1 ? null : place);
    setChanging(area);
    setRule({ rule: area.rule, wanted: area.wanted, point: area.point });
  }

  const step = (to: number | null, act: (index: number, from?: number) => void, from: number | null) => (to === null ? undefined : () => act(to, from!));
  const hidden = hiding.index === null ? null : elements[hiding.index];
  const isSelecting = !isReadying || isHiding;

  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      className="fixed inset-0 m-0 size-full max-h-none max-w-none flex-col bg-background text-foreground open:flex"
    >
      <header className="flex flex-wrap items-center gap-x-2 gap-y-2 border-b px-3 pt-[max(env(safe-area-inset-top),0.5rem)] pb-2 sm:px-4">
        <h1 id={titleId} className="font-bold tracking-tight max-md:sr-only">
          Choose what to watch
        </h1>
        {!again && (
          <fieldset className="flex rounded-lg border bg-card p-0.5">
            <legend className="sr-only">What to do</legend>
            {[true, false].map((readying) => (
              <label
                key={String(readying)}
                className="relative flex min-h-11 cursor-pointer items-center rounded-md px-2 text-sm font-medium has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-2 sm:px-4"
              >
                <input
                  type="radio"
                  name="chooser-side"
                  checked={isReadying === readying}
                  onChange={() => switchTo(readying)}
                  className="absolute inset-0 cursor-pointer appearance-none rounded-md outline-none"
                />
                {readying ? "Get it ready" : "Choose"}
              </label>
            ))}
          </fieldset>
        )}
        <p className="min-w-0 flex-1 truncate text-sm text-muted-foreground max-sm:hidden" dir="ltr">
          {preview.url}
        </p>
        <Button type="button" onClick={close} className="ml-auto max-sm:px-3">
          Done
        </Button>
      </header>
      <div className="grid min-h-0 flex-1 grid-rows-[minmax(5.5rem,1fr)_auto] beside:grid-cols-[minmax(0,1fr)_20rem] beside:grid-rows-[minmax(0,1fr)]">
        <PagePicture
          preview={preview}
          picked={isReadying ? (hidden?.box ?? null) : (element?.box ?? null)}
          watched={isReadying ? [] : [...elements.filter((e) => watched.some((area) => area.selector === e.selector)).map((e) => e.box), ...watched.flatMap((area) => (area.box && area.key !== changing?.key ? [area.box] : []))]}
          isDrawing={!isReadying && isDrawing}
          box={box}
          onBox={setBox}
          likely={isReadying || isDrawing ? [] : shown.map((i) => elements[i].box)}
          isTool={!isSelecting}
          tapping={isReadying && live.busy ? tapped : undefined}
          onTap={(index, x, y) => {
            if (!isReadying) choose(index);
            else if (!isHiding) tap(x, y);
            else hiding.set(index);
            if (isHiding) setFolded(false);
          }}
        />
        {isReadying ? (
          <ReadyPanel
            preview={preview}
            live={live}
            asksFirst={waiting !== undefined}
            onAnswerFirst={(yes) => {
              const place = waiting;
              setWaiting(undefined);
              if (!yes || !place) return;
              setUnderstood(true);
              setTapped(place);
              live.act({ do: "tap", ...place });
            }}
            hiding={
              isHiding
                ? {
                    words: hidden ? describe(hidden) : "",
                    onSmaller: step(hiding.inner, hiding.set, hiding.from),
                    onLarger: step(hiding.outer, hiding.set, hiding.from),
                    onHide: hidden
                      ? () => {
                          setTapped(undefined);
                          live.act({ do: "hide", selector: hidden.selector });
                          setIsHiding(false);
                          hiding.set(null);
                        }
                      : undefined,
                    onCancel: () => {
                      setIsHiding(false);
                      hiding.set(null);
                    },
                  }
                : null
            }
            onHideAPart={() => setIsHiding(true)}
            onTap={tap}
            onDone={() => switchTo(false)}
            folded={folded}
            onFold={setFolded}
          />
        ) : (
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
            onDraw={() => draw()}
            onBox={setBox}
            onStopDrawing={() => choose(null)}
            onSmaller={changing ? undefined : step(selection.inner, choose, selection.from)}
            onLarger={changing ? undefined : step(selection.outer, choose, selection.from)}
            onPick={choose}
            onSave={save}
            onChange={change}
            onRemove={(key) => {
              if (key === changing?.key) choose(null);
              setDone(`Removed “${watched.find((area) => area.key === key)!.name}”.`);
              onRemove(key);
            }}
          />
        )}
      </div>
    </dialog>
  );
}

/** What's selected. Kept by its selector, because after a step the page has other elements in other places. */
function useSelection(elements: PageElement[]) {
  const [selection, setSelection] = useState<{ selector: string; from: string } | "page" | null>(null);
  const place = (selector: string) => {
    const index = elements.findIndex((element) => element.selector === selector);
    return index === -1 ? null : index;
  };
  const isPage = selection === "page";
  const index = selection === null || selection === "page" ? null : place(selection.selector);
  const from = selection === null || selection === "page" || index === null ? null : (place(selection.from) ?? index);
  return {
    isPage,
    index,
    from,
    outer: index === null ? null : larger(elements, index),
    inner: index === null || from === null ? null : smaller(elements, index, from),
    /** `from`: what was tapped at first. */
    set: (index: number | "page" | null, from?: number) =>
      setSelection(typeof index === "number" ? { selector: elements[index].selector, from: elements[from ?? index].selector } : index),
  };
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
