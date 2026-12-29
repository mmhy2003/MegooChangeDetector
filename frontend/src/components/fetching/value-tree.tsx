import { Check, ChevronRight } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { at, isGroup, isList, isLong, keyOf, labelOf, openAtFirst, rows, search as find, shortly, showMore, type MoreRow, type ValueRow } from "@/lib/answer";
import type { Answer, Place } from "@/lib/types";
import { cn } from "@/lib/utils";

const DEEPEST = 4; // levels that are moved in. After that there's no room for it on a phone
const MORE = 50;

type Props = {
  answer: Answer;
  search: string;
  chosen: ReadonlySet<string>; // see keyOf
  isFull: boolean; // no more can be chosen
  onToggle: (place: Place) => void;
};

type Row = ValueRow | MoreRow;
const idOf = (row: Row) => ("more" in row ? `more ${row.key}` : row.key);
const pathOf = (place: Place) => place.slice(0, -1).map((step) => labelOf([step])).join(" › ");

/** The answer, with a tick for each value that is watched. */
export function ValueTree({ answer, search, chosen, isFull, onToggle }: Props) {
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => openAtFirst(answer));
  const [shown, setShown] = useState<ReadonlyMap<string, number>>(new Map());
  const isSearching = search.trim() !== "";
  const found = useMemo(() => find(answer, search), [answer, search]);
  const all = useMemo<Row[]>(
    () =>
      isSearching
        ? found.places.map((place) => ({ key: keyOf(place), place, label: labelOf(place), level: 0, value: at(answer, place), canOpen: isLong(at(answer, place)), isOpen: opened.has(keyOf(place)) && isLong(at(answer, place)) }))
        : rows(answer, opened, shown),
    [answer, isSearching, found, opened, shown],
  );

  const tree = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<string>(); // the one row that Tab reaches
  const current = Math.max(0, all.findIndex((row) => idOf(row) === active));
  const focusNext = useRef<string>(undefined); // a row that isn't there yet
  const focus = (id: string) => {
    setActive(id);
    const row = [...tree.current!.children].find((row) => (row as HTMLElement).dataset.id === id);
    if (row) (row as HTMLElement).focus();
    else focusNext.current = id;
  };
  useEffect(() => {
    if (!focusNext.current) return;
    const id = focusNext.current;
    focusNext.current = undefined;
    focus(id);
  });

  const setOpen = (row: ValueRow, isOpen: boolean) => setOpened((opened) => new Set(isOpen ? [...opened, row.key] : [...opened].filter((key) => key !== row.key)));

  function more({ key }: MoreRow) {
    const before = shown.get(key) ?? MORE;
    const place = JSON.parse(key) as Place;
    const list = at(answer, place);
    const next = isGroup(list) ? list.g[before][0] : before;
    setShown(showMore(shown, key));
    focusNext.current = keyOf([...place, next]);
    setActive(focusNext.current);
  }

  const canTick = (row: ValueRow) => !isFull || chosen.has(row.key);
  const tick = (row: ValueRow) => canTick(row) && onToggle(row.place);

  function onKeyDown(event: KeyboardEvent, row: Row) {
    const go = (to: number) => all[to] && focus(idOf(all[to]));
    const isValue = !("more" in row);
    switch (event.key) {
      case "ArrowDown":
        go(current + 1);
        break;
      case "ArrowUp":
        go(current - 1);
        break;
      case "Home":
        go(0);
        break;
      case "End":
        go(all.length - 1);
        break;
      case "ArrowRight":
        if (isValue && row.canOpen) if (row.isOpen) go(current + 1);
          else setOpen(row, true);
        break;
      case "ArrowLeft":
        if (isValue && row.isOpen) setOpen(row, false);
        else if (!isSearching && row.key !== all[0].key) focus("more" in row ? row.key : keyOf(row.place.slice(0, -1)));
        break;
      case " ":
      case "Enter":
        if (isValue) tick(row);
        else more(row);
        break;
      default:
        return;
    }
    event.preventDefault();
  }

  return (
    <>
      <div ref={tree} role="tree" aria-label="Values" aria-multiselectable="true" className="min-w-0 rounded-lg border bg-card py-1 empty:hidden">
        {all.map((row, i) => {
          const id = idOf(row);
          const common = {
            "data-id": id,
            role: "treeitem",
            "aria-level": row.level + 1,
            tabIndex: i === current ? 0 : -1,
            onFocus: () => setActive(id),
            onKeyDown: (event: KeyboardEvent) => onKeyDown(event, row),
            style: { paddingLeft: `${0.75 + Math.min(DEEPEST, Math.max(0, row.level - 1))}rem` },
          };
          const looks = "flex min-h-11 min-w-0 cursor-pointer items-center gap-1.5 outline-offset-[-2px] focus-visible:outline-2";
          if ("more" in row) {
            const label = `Show ${Math.min(MORE, row.more)} more of ${row.more}`;
            return (
              <div key={id} {...common} aria-label={label} onClick={() => more(row)} className={cn(looks, "pr-3 text-sm font-medium underline underline-offset-4")}>
                {label}
              </div>
            );
          }
          const { place, label, value, canOpen, isOpen } = row;
          const isTicked = chosen.has(row.key);
          const path = (isSearching || row.level > DEEPEST + 1) && place.length > 1 ? pathOf(place) : "";
          const isWhole = isList(value) || isGroup(value);
          return (
            <div
              key={id}
              {...common}
              aria-label={`${label}, ${shortly(value)}${path && `, in ${path}`}`}
              aria-expanded={canOpen ? isOpen : undefined}
              aria-checked={isTicked}
              aria-disabled={!canTick(row) || undefined}
              onClick={(event) => {
                if (canOpen && !(event.target as Element).closest("[data-tick]")) setOpen(row, !isOpen);
                else tick(row);
              }}
              className={cn(looks, "hover:bg-accent", isTicked && "bg-accent shadow-[inset_3px_0_var(--primary)]")}
            >
              <ChevronRight aria-hidden="true" className={cn("size-4 shrink-0 text-muted-foreground transition-transform", !canOpen && "invisible", isOpen && "rotate-90")} />
              <span className="grid min-w-0 flex-1 py-1.5 text-sm">
                <span className={cn("min-w-0", isOpen && !isWhole ? "wrap-anywhere whitespace-pre-line" : "truncate")}>
                  <span className="mr-1.5 text-muted-foreground">
                    {label}
                    {typeof place.at(-1) === "number" && "."}
                  </span>{" "}
                  <bdi className={cn(isWhole ? "text-muted-foreground" : "font-mono", isTicked && "font-semibold")}>{shortly(value)}</bdi>
                </span>{" "}
                {path && (
                  <span className="order-first truncate text-xs text-muted-foreground" dir="auto">
                    in {path}
                  </span>
                )}
              </span>
              <span data-tick="" className="grid size-11 shrink-0 place-items-center">
                <span className={cn("grid size-5 place-items-center rounded border border-input", isTicked && "border-primary bg-primary text-primary-foreground", !canTick(row) && "opacity-40")}>
                  {isTicked && <Check className="size-4" aria-hidden="true" />}
                </span>
              </span>
            </div>
          );
        })}
      </div>
      <p role="status" className="text-sm text-muted-foreground empty:hidden">
        {isSearching && all.length === 0 && "Nothing found."}
        {isSearching && found.isCut && `The first ${all.length} are shown. Type more to find the right one.`}
      </p>
    </>
  );
}
