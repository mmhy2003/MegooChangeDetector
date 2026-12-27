import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Sheet } from "@/components/chooser/sheet";
import type { LivePage } from "@/components/chooser/use-preview";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { stepSentence } from "@/lib/steps";
import type { Preview, Step } from "@/lib/types";

const SLOW_AFTER = 10_000;

/** A part that was selected to be hidden. */
export type Hiding = { words: string; onSmaller?: () => void; onLarger?: () => void; onHide?: () => void; onCancel: () => void };

type Props = {
  preview: Preview;
  live: LivePage;
  asksFirst: boolean; // they're signed in, and haven't said yet that they know what that means
  onAnswerFirst: (yes: boolean) => void;
  hiding: Hiding | null;
  onHideAPart: () => void;
  onTap: (x: number, y: number) => void;
  onDone: () => void; // goes on with choosing
  folded: boolean;
  onFold: (folded: boolean) => void;
};

/** What was done to get the page ready, and what else can be done. */
export function ReadyPanel({ preview, live, asksFirst, onAnswerFirst, hiding, onHideAPart, onTap, onDone, folded, onFold }: Props) {
  const { steps, question, note, step_problem: failed } = preview;
  const isOpen = preview.live === "open";
  const isFree = isOpen && !live.busy;
  const [goesUp, setGoesUp] = useState(0);
  const up = () => setGoesUp((n) => n + 1);
  return (
    <Sheet label="Get it ready" folded={folded} onFold={onFold} goesUp={goesUp + (question ? 0.5 : 0) + (asksFirst ? 0.25 : 0)}>
      <div className="grid gap-3">
        <p role="status" className="text-sm font-medium wrap-anywhere empty:hidden">
          <Doing preview={preview} busy={live.busy} />
          {!live.busy && note}
        </p>
        <FormError>{live.error}</FormError>
        {!live.busy && preview.live === null && (
          <Button type="button" data-first onClick={live.open} className="justify-self-start">
            Open it again
          </Button>
        )}
        {isFree && failed && !question && <Attention>Can&apos;t tap “{failed}”. Do it again, or remove the step.</Attention>}
        {isFree && !failed && preview.covered && !question && !hiding && <Attention>Something is in the way. Close it first.</Attention>}
        {asksFirst && (
          <Question
            text="You're signed in here. What you tap on really happens, now and at every check."
            yes="Go on"
            no="Cancel"
            onAnswer={(yes) => {
              up();
              onAnswerFirst(yes);
            }}
          />
        )}
        {isFree && question && (
          <Question
            text={
              question.about === "risky"
                ? `“${question.words}” would be tapped again at every check. Keep this step?`
                : "This leads to another page. Watch that page instead?"
            }
            more={question.url}
            yes={question.about === "risky" ? "Yes, tap it" : "Watch that page"}
            no="No"
            onAnswer={(yes) => {
              up();
              live.act({ do: "answer", yes, number: preview.number });
            }}
          />
        )}
      </div>

      {hiding ? (
        <div className="grid gap-3">
          <p aria-live="polite" data-start tabIndex={-1} className="line-clamp-3 font-medium wrap-anywhere outline-offset-2" dir="auto">
            {hiding.onHide ? `Selected: ${hiding.words}` : "Tap on what you want to hide."}
          </p>
          <div className="grid grid-cols-2 gap-2">
            <Button type="button" variant="outline" disabled={!hiding.onSmaller} onClick={hiding.onSmaller}>
              Smaller
            </Button>
            <Button type="button" variant="outline" disabled={!hiding.onLarger} onClick={hiding.onLarger}>
              Larger
            </Button>
            <Button type="button" variant="outline" onClick={() => (up(), hiding.onCancel())}>
              Cancel
            </Button>
            <Button type="button" disabled={!hiding.onHide || !isFree} onClick={() => (up(), hiding.onHide?.())}>
              Hide this
            </Button>
          </div>
        </div>
      ) : (
        <>
          <section className="grid gap-1">
            <h2 data-start tabIndex={-1} className="font-semibold outline-offset-2">
              Before every check
            </h2>
            {steps.length === 0 ? (
              <p className="text-sm text-muted-foreground">Use the page as you normally would. The app does the same before every check.</p>
            ) : (
              <ol aria-label="Before every check" className="divide-y">
                {steps.map((step, i) => (
                  <StepItem
                    key={i}
                    step={step}
                    number={i + 1}
                    disabled={!isFree}
                    onNeeded={(needed) => live.setNeeded(i, needed)}
                    onRemove={() => {
                      up();
                      live.act({ do: "remove", index: i });
                    }}
                  />
                ))}
              </ol>
            )}
          </section>
          <div className="grid grid-cols-2 gap-2">
            <Button type="button" variant="outline" className="h-auto whitespace-normal" disabled={!isFree} onClick={() => live.act({ do: "scroll" })}>
              Scroll to the end
            </Button>
            <Button type="button" variant="outline" className="h-auto whitespace-normal" disabled={!isFree} onClick={() => (up(), onHideAPart())}>
              Hide a part
            </Button>
          </div>
          <Button type="button" onClick={onDone}>
            Choose what to watch
          </Button>
          {isOpen && (
            <Tappable
              things={preview.tappable}
              disabled={!isFree}
              onTap={(x, y) => {
                up();
                onTap(x, y);
              }}
            />
          )}
          <p className="text-sm text-muted-foreground">The app asks before risky taps, but it can&apos;t recognise every one.</p>
        </>
      )}
    </Sheet>
  );
}

function Doing({ preview, busy }: { preview: Preview; busy: boolean }) {
  const doing = preview.live === "opening" ? "Opening the page…" : busy ? "One moment…" : null;
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!doing) return;
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [doing]);
  return doing && (slow ? `${doing} This takes longer than usual.` : doing);
}

function Attention({ children }: { children: ReactNode }) {
  return <p className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm wrap-anywhere text-attention-surface-foreground">{children}</p>;
}

/** Something that the user has to decide before it goes on. It gets the focus. */
function Question({ text, more, yes, no, onAnswer }: { text: string; more?: string; yes: string; no: string; onAnswer: (yes: boolean) => void }) {
  const textId = useId();
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => first.current?.focus(), []);
  return (
    <div role="group" aria-label="Question" aria-describedby={textId} className="grid gap-3 rounded-lg border bg-accent p-3">
      <div id={textId} className="grid gap-1 text-sm">
        <p className="wrap-anywhere" dir="auto">
          {text}
        </p>
        {more && (
          <p className="text-muted-foreground wrap-anywhere" dir="ltr">
            {more}
          </p>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Button ref={first} data-first type="button" variant="outline" className="h-auto whitespace-normal" onClick={() => onAnswer(false)}>
          {no}
        </Button>
        <Button type="button" className="h-auto whitespace-normal" onClick={() => onAnswer(true)}>
          {yes}
        </Button>
      </div>
    </div>
  );
}

const NEEDED = "has to be there";
const OPTIONAL = "if it's there";

type StepProps = { step: Step; number: number; disabled: boolean; onNeeded: (needed: boolean) => void; onRemove: () => void };

function StepItem({ step, number, disabled, onNeeded, onRemove }: StepProps) {
  const sentence = stepSentence(step);
  return (
    <li className="grid gap-2 py-2">
      <p className="text-sm font-medium wrap-anywhere" dir="auto">
        {number}. {sentence}
      </p>
      <div className="flex flex-wrap gap-2">
        {step.do === "tap" && (
          <select
            aria-label={`Step ${number}`}
            className={`${SELECT} w-auto flex-1 basis-32 text-sm`}
            disabled={disabled}
            value={step.needed ? NEEDED : OPTIONAL}
            onChange={(event) => onNeeded(event.target.value === NEEDED)}
          >
            <option value={OPTIONAL}>{OPTIONAL}</option>
            <option value={NEEDED}>{NEEDED}</option>
          </select>
        )}
        <Button type="button" variant="ghost" disabled={disabled} aria-label={`Remove step ${number}: ${sentence}`} onClick={onRemove}>
          Remove
        </Button>
      </div>
    </li>
  );
}

const MOST_SHOWN = 12;

/** For those who can't use the picture, or find it too small. */
function Tappable({ things, disabled, onTap }: { things: Preview["tappable"]; disabled: boolean; onTap: (x: number, y: number) => void }) {
  const id = useId();
  const [search, setSearch] = useState("");
  const wanted = search.trim().toLowerCase();
  const found = things.filter(({ words }) => words.toLowerCase().includes(wanted));
  if (things.length === 0) return null;
  return (
    <section className="grid gap-1.5">
      <h2 className="font-semibold">What can be tapped</h2>
      {things.length > MOST_SHOWN && (
        <div className="grid gap-1.5">
          <Label htmlFor={id}>Search</Label>
          <Input id={id} type="search" value={search} onChange={(event) => setSearch(event.target.value)} autoComplete="off" />
        </div>
      )}
      <ul aria-label="What can be tapped" className="max-h-64 overflow-y-auto rounded-lg border">
        {found.map(({ words, x, y }, i) => (
          <li key={`${i}-${x}-${y}`} className="border-b last:border-b-0">
            <button
              type="button"
              disabled={disabled}
              onClick={() => onTap(x, y)}
              className="min-h-11 w-full px-3 py-2 text-left text-sm wrap-anywhere outline-offset-[-2px] hover:bg-accent focus-visible:outline-2 disabled:opacity-50"
              dir="auto"
            >
              {words}
            </button>
          </li>
        ))}
        {found.length === 0 && <li className="px-3 py-2 text-sm text-muted-foreground">That isn&apos;t on the page.</li>}
      </ul>
    </section>
  );
}
