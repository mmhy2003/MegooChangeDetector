import { useId, type ReactNode } from "react";

import { Field } from "@/components/form";
import { Check } from "@/components/more-options";
import { Wanted } from "@/components/chooser/rule-choice";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { at, isList, kindOf, nameFor, placeOf, rulesFor, sentenceFor, shortly, waysTo, wordsOf, type ValueKind } from "@/lib/answer";
import { needs, withRule } from "@/lib/rules";
import type { Answer, PathPart, Rule } from "@/lib/types";

/** A value that is watched, as the form keeps it. */
export type EditedValue = Rule & {
  key: string;
  id?: string;
  name: string;
  path: PathPart[];
  new_by: string | null;
  text: string | null;
  may_disappear: boolean;
};

const WITH_ENTRIES = ["added", "word"];

/** What it is, if the answer hasn't been fetched. */
function guess({ rule, text, new_by }: EditedValue): ValueKind {
  if (new_by !== null || WITH_ENTRIES.includes(rule)) return "list";
  if (rule === "becomes" || text === "true" || text === "false") return "yes_no";
  return "empty"; // so everything else can be chosen
}

const idOf = ({ rule, wanted }: Rule) => (rule === "becomes" ? `${rule} ${wanted}` : rule);

type Props = {
  form: string; // the id of the form it belongs to, which is further down on the page
  answer?: Answer;
  value: EditedValue;
  onChange: (changed: Partial<EditedValue>) => void;
  onRemove: () => void;
};

export function ValueItem({ form, answer, value, onChange, onRemove }: Props) {
  const id = useId();
  const place = answer === undefined ? null : placeOf(answer, value.path);
  const now = answer !== undefined && place ? at(answer, place) : undefined;
  const kind = now === undefined ? guess(value) : kindOf(now);
  const usual = rulesFor(kind);
  const choices = usual.some((rule) => idOf(rule) === idOf(value)) ? usual : [...usual, value];
  const ways = answer !== undefined && place ? waysTo(answer, place, value.path) : [];
  const hasEntries = WITH_ENTRIES.includes(value.rule);

  function changePath(step: number, way: PathPart) {
    const path = value.path.with(step, way);
    // Its name goes along, unless the user has given it one.
    onChange({ path, ...(value.name === nameFor(value.path) && { name: nameFor(path) }) });
  }

  return (
    <li className="grid min-w-0 gap-3 rounded-lg border bg-card p-3">
      <Field form={form} label="Name" value={value.name} onChange={(event) => onChange({ name: event.target.value })} maxLength={100} required />
      <p className="line-clamp-3 text-sm wrap-anywhere text-muted-foreground" dir="auto">
        {answer !== undefined && !place ? "Not in this answer" : `Now: ${now === undefined ? value.text || "Empty now" : shortly(now)}`}
      </p>
      {ways.map(({ step, list, ways }) => (
        <Radios
          key={step}
          title={`Which entry of “${list}”`}
          choices={ways.map((way) => ({ id: JSON.stringify(way), words: sentenceFor(way) }))}
          value={JSON.stringify(value.path[step])}
          onChange={(chosen) => changePath(step, JSON.parse(chosen))}
        />
      ))}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor={id}>Tell me when</Label>
          <select
            id={id}
            form={form}
            className={SELECT}
            value={idOf(value)}
            onChange={(event) => {
              const chosen = choices.find((rule) => idOf(rule) === event.target.value)!;
              const rule = chosen.rule === "becomes" ? { rule: chosen.rule, wanted: chosen.wanted } : withRule(value, chosen.rule);
              // Without the value, the word isn't there either.
              onChange({ rule: rule.rule, wanted: rule.wanted, ...(chosen.rule === "lacks" && value.rule !== "lacks" && { may_disappear: true }) });
            }}
          >
            {choices.map((rule) => (
              <option key={idOf(rule)} value={idOf(rule)}>
                {wordsOf(rule, kind)}
              </option>
            ))}
          </select>
        </div>
        {needs(value.rule) && (
          <div className="grid gap-1.5">
            <Wanted value={value} onChange={({ wanted }) => onChange({ wanted })} form={form} required />
          </div>
        )}
      </div>
      {hasEntries && now !== undefined && isList(now) && now.l.length > 0 && (
        <Radios
          title="An entry is new when"
          choices={[...new Set([...(value.new_by ? [value.new_by] : []), ...now.ids])].map((name) => ({ id: name, words: <>its {name} is new</> })).concat({ id: "", words: <>anything in it is new</> })}
          value={value.new_by ?? ""}
          onChange={(new_by) => onChange({ new_by })}
        />
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        {value.rule === "gone" ? <span /> : <Check label="May disappear" checked={value.may_disappear} onChange={(event) => onChange({ may_disappear: event.target.checked })} />}
        <Button type="button" variant="ghost" aria-label={`Remove ${value.name}`} onClick={onRemove}>
          Remove
        </Button>
      </div>
    </li>
  );
}

function Radios({ title, choices, value, onChange }: { title: string; choices: { id: string; words: ReactNode }[]; value: string; onChange: (id: string) => void }) {
  const name = useId();
  return (
    <fieldset className="grid min-w-0">
      <legend className="text-sm font-medium wrap-anywhere">{title}</legend>
      {choices.map(({ id, words }) => (
        <label key={id} className="flex min-h-11 min-w-0 cursor-pointer items-center gap-2.5 text-sm">
          <input type="radio" name={name} checked={value === id} onChange={() => onChange(id)} className="size-5 shrink-0 accent-primary outline-offset-2 focus-visible:outline-2" />
          <span className="min-w-0 wrap-anywhere">{words}</span>
        </label>
      ))}
    </fieldset>
  );
}
