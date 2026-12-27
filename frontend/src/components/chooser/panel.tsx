import { ChevronDown, ChevronUp } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import type { Watched } from "@/components/chooser/chooser";
import { RuleRadios } from "@/components/chooser/rule-choice";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { findText } from "@/lib/picking";
import { alreadyTrue, KINDS, kindOf, missing, readNumber, sentence, written, type Kind } from "@/lib/rules";
import type { PageElement, Preview, Rule, RuleCode } from "@/lib/types";

/** `element` is null for the whole page, and for something that isn't on it any more. */
export type Selected = { kind: Kind | null; element: PageElement | null; choices: RuleCode[] };

type Props = {
  preview: Preview;
  selected: Selected | null;
  rule: Rule;
  onRule: (rule: Rule) => void;
  watched: Watched[];
  again?: Watched;
  message?: string;
  saving: boolean; // a change to what's being watched
  done?: string; // what has just happened
  isDouble: boolean;
  likely: number[];
  picked: number | null;
  folded: boolean;
  onFold: (folded: boolean) => void;
  onSmaller?: () => void;
  onLarger?: () => void;
  onPick: (index: number | "page") => void;
  onSave: () => void;
  onChange: (area: Watched) => void;
  onRemove: (key: string) => void;
};

/** What's selected, when to tell about it, and what has been chosen before. */
export function Panel(props: Props) {
  const { preview, selected, rule, onRule, watched, again, folded, onFold } = props;
  const [problem, setProblem] = useState<string>();
  const wanted = useRef<HTMLInputElement>(null);
  const bodyId = useId();
  const body = useRef<HTMLDivElement>(null);

  // What was chosen in a list further down is described at the top, where the choices are. And after adding or
  // removing something, the button for it is gone.
  const goesUp = useRef(false);
  useEffect(() => {
    if (!goesUp.current) return;
    goesUp.current = false;
    body.current!.scrollTop = 0;
    const next = ["input[type=radio]:checked", "[data-save]", "[data-start]"];
    next.map((selector) => body.current!.querySelector<HTMLElement>(selector)).find(Boolean)?.focus();
  });

  function save() {
    const lacks = again ? null : missing(rule);
    setProblem(lacks ?? undefined);
    if (lacks) wanted.current?.focus();
    else {
      goesUp.current = true;
      props.onSave();
    }
  }

  return (
    <section aria-label="What to watch" className="flex max-h-[62dvh] min-h-0 flex-col border-t bg-card beside:max-h-none beside:border-t-0 beside:border-l">
      <Button type="button" variant="ghost" aria-expanded={!folded} aria-controls={bodyId} onClick={() => onFold(!folded)} className="w-full shrink-0 rounded-none beside:hidden">
        {folded ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
        {folded ? "Show the choices" : "Show the page"}
      </Button>
      <div id={bodyId} ref={body} className={`grid min-h-0 content-start gap-4 overflow-y-auto p-3 pb-[max(env(safe-area-inset-bottom),0.75rem)] beside:p-4 ${folded ? "max-beside:hidden" : ""}`}>
        <FormError>{props.message}</FormError>
        {again && <p className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm wrap-anywhere text-attention-surface-foreground">Tap on “{again.name}” to pick it again.</p>}
        <div className="grid gap-3">
          <p role="status" className="text-sm font-medium wrap-anywhere empty:hidden">
            {props.done}
          </p>
          <Description selected={selected} />
          {selected && (
            <>
              {(props.onSmaller || props.onLarger) && (
                <div className="grid grid-cols-2 gap-2">
                  <Button type="button" variant="outline" disabled={!props.onSmaller} onClick={props.onSmaller}>
                    Smaller
                  </Button>
                  <Button type="button" variant="outline" disabled={!props.onLarger} onClick={props.onLarger}>
                    Larger
                  </Button>
                </div>
              )}
              {again ? (
                <p className="text-sm wrap-anywhere">You&apos;ll hear when {sentence(again, again.kind)}, as before.</p>
              ) : (
                <>
                  {selected.element && <HowItIsRead element={selected.element} rule={rule} onRule={onRule} />}
                  <RuleRadios
                    choices={selected.choices}
                    kind={selected.kind}
                    value={rule}
                    onChange={(rule) => {
                      setProblem(undefined);
                      onRule(rule);
                    }}
                    problem={problem}
                    wantedRef={wanted}
                    onEnter={save}
                  />
                  <p role="status" className="text-sm text-muted-foreground empty:hidden">
                    {alreadyTrue(rule, selected.element) && "That's the case already. You'll hear when it happens again."}
                  </p>
                </>
              )}
              <Button type="button" data-save disabled={props.isDouble && !again} onClick={save}>
                {again ? "Watch this" : props.isDouble ? "Already watching" : props.saving ? "Save" : "Add"}
              </Button>
            </>
          )}
        </div>
        {!again && (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              goesUp.current = true;
              props.onPick("page");
            }}
          >
            Whole page
          </Button>
        )}
        <Find
          elements={preview.elements}
          likely={props.likely}
          picked={props.picked}
          onPick={(index) => {
            goesUp.current = true;
            props.onPick(index);
          }}
        />
        {preview.shortened && <p className="text-sm text-muted-foreground">This page is longer than shown. Use “Find on the page” for the rest.</p>}
        {preview.text_shortened && (
          <p className="text-sm text-muted-foreground">This page is very long. If you watch the whole page, only the first 200,000 characters are compared.</p>
        )}
        {!again && watched.length > 0 && (
          <section className="grid gap-1">
            <h2 className="font-semibold">Watching {watched.length}</h2>
            <ul aria-label="Already chosen" className="divide-y">
              {watched.map((area) => (
                <li key={area.key} className="grid gap-1 py-2">
                  <p className="text-sm font-medium wrap-anywhere" dir="auto">
                    {area.name}
                  </p>
                  <p className="text-sm wrap-anywhere text-muted-foreground">{sentence(area, area.kind)}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      aria-label={`Change ${area.name}`}
                      onClick={() => {
                        goesUp.current = true;
                        props.onChange(area);
                      }}
                    >
                      Change
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      aria-label={`Remove ${area.name}`}
                      onClick={() => {
                        goesUp.current = true;
                        props.onRemove(area.key);
                      }}
                    >
                      Remove
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </section>
  );
}

const WITHOUT_TEXT = { picture: "A picture without a description", list: "Several pictures", empty: "Nothing in it yet", text: "" };

const describe = ({ text, label, kind }: PageElement) => text.replaceAll("\n", " ") || label || WITHOUT_TEXT[kind];

function Description({ selected }: { selected: Selected | null }) {
  const { kind, element } = selected ?? {};
  return (
    <div>
      {kind && kind !== "page" && <p className="text-sm text-muted-foreground">{KINDS[kind]}</p>}
      <p aria-live="polite" data-start tabIndex={-1} className="line-clamp-3 font-medium wrap-anywhere outline-offset-2" dir="auto">
        {!selected ? "Tap on what you want to watch." : element ? `Selected: ${describe(element)}` : kind === "page" ? "Selected: Whole page" : "It isn't on the page at the moment."}
      </p>
    </div>
  );
}

/** What the app takes a number for. "1.299" can mean two things, and only the user knows. */
function HowItIsRead({ element, rule, onRule }: { element: PageElement; rule: Rule; onRule: Props["onRule"] }) {
  const number = readNumber(element, rule.point);
  if (!number) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 text-sm">
      <p>Read as {written(number.value)}</p>
      {number.other && (
        <Button type="button" variant="ghost" className="underline underline-offset-4" onClick={() => onRule({ ...rule, point: number.other!.point })}>
          It&apos;s {written(number.other.value)}
        </Button>
      )}
    </div>
  );
}

/** Everything can be chosen from here too, so nobody has to see the picture or tap on it. */
function Find({ elements, likely, picked, onPick }: { elements: PageElement[]; likely: number[]; picked: number | null; onPick: Props["onPick"] }) {
  const id = useId();
  const [search, setSearch] = useState("");
  const found = search.trim() ? findText(elements, search) : likely;
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>Find on the page</Label>
      <Input id={id} type="search" value={search} onChange={(event) => setSearch(event.target.value)} autoComplete="off" />
      {search.trim() && found.length === 0 && <p className="text-sm text-muted-foreground">That isn&apos;t on the page.</p>}
      {found.length > 0 && (
        <ul aria-label={search.trim() ? "Found" : "Likely parts"} className="max-h-64 overflow-y-auto rounded-lg border">
          {found.map((index) => (
            <li key={index} className="border-b last:border-b-0">
              <button
                type="button"
                aria-pressed={picked === index}
                onClick={() => onPick(index)}
                className="min-h-11 w-full px-3 py-2 text-left text-sm wrap-anywhere outline-offset-[-2px] hover:bg-accent focus-visible:outline-2 aria-pressed:bg-accent aria-pressed:font-semibold"
              >
                <span className="line-clamp-2" dir="auto">
                  {describe(elements[index])}
                </span>
                {!["text", "number"].includes(kindOf(elements[index])) && <span className="text-muted-foreground">{KINDS[kindOf(elements[index])]}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
