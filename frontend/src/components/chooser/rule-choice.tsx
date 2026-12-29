import { useId, type Ref } from "react";

import { FormError } from "@/components/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { LEVELS, needs, withRule, wordsFor, type Kind } from "@/lib/rules";
import type { Level, Rule, RuleCode } from "@/lib/types";

type Props = {
  choices: RuleCode[];
  kind: Kind | null;
  value: Rule;
  onChange: (value: Rule) => void;
};

/** When to tell about a part, with everything to choose from in sight. */
export function RuleRadios({ choices, kind, value, onChange, problem, wantedRef, onEnter }: Props & { problem?: string; wantedRef: Ref<HTMLInputElement>; onEnter: () => void }) {
  const name = `rule${useId()}`;
  return (
    <fieldset className="grid min-w-0">
      <legend className="mb-1 font-semibold">Tell me when</legend>
      {choices.map((code) => (
        <div key={code} className="grid">
          <label className="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm">
            <input
              type="radio"
              name={name}
              checked={value.rule === code}
              onChange={() => onChange(withRule(value, code))}
              className="size-5 shrink-0 accent-primary outline-offset-2 focus-visible:outline-2"
            />
            {wordsFor(code, kind)}
          </label>
          {value.rule === code && needs(code) === "level" && (
            <div className="pb-2 pl-7.5">
              <LevelRadios value={value} onChange={onChange} />
            </div>
          )}
          {value.rule === code && needs(code) && needs(code) !== "level" && (
            <div className="grid gap-1.5 pb-2 pl-7.5">
              <Wanted value={value} onChange={onChange} problem={problem} ref={wantedRef} onKeyDown={(event) => event.key === "Enter" && onEnter()} />
            </div>
          )}
        </div>
      ))}
    </fieldset>
  );
}

/** How different it has to look. */
export function LevelRadios({ value, onChange }: { value: Rule; onChange: Props["onChange"] }) {
  const name = `level${useId()}`;
  return (
    <fieldset className="grid min-w-0">
      <legend className="mb-1 text-sm font-medium">How much has to change?</legend>
      <div className="flex flex-wrap gap-x-4">
        {(Object.keys(LEVELS) as Level[]).map((level) => (
          <label key={level} className="flex min-h-11 cursor-pointer items-center gap-2 text-sm">
            <input
              type="radio"
              name={name}
              checked={value.wanted === level}
              onChange={() => onChange({ ...value, wanted: level })}
              className="size-5 shrink-0 accent-primary outline-offset-2 focus-visible:outline-2"
            />
            {LEVELS[level]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** The same in little space, for a form. */
export function RuleSelect({ choices, kind, value, onChange, form }: Props & { form: string }) {
  const id = useId();
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div className="grid gap-1.5">
        <Label htmlFor={id}>Tell me when</Label>
        <select id={id} form={form} className={SELECT} value={value.rule} onChange={(event) => onChange(withRule(value, event.target.value as RuleCode))}>
          {choices.map((code) => (
            <option key={code} value={code}>
              {wordsFor(code, kind)}
            </option>
          ))}
        </select>
      </div>
      {needs(value.rule) === "level" && (
        <div className="grid gap-1.5">
          <Label htmlFor={`${id}-level`}>How much has to change?</Label>
          <select id={`${id}-level`} form={form} className={SELECT} value={value.wanted ?? ""} onChange={(event) => onChange({ ...value, wanted: event.target.value })}>
            {Object.entries(LEVELS).map(([level, words]) => (
              <option key={level} value={level}>
                {words}
              </option>
            ))}
          </select>
        </div>
      )}
      {needs(value.rule) && needs(value.rule) !== "level" && (
        <div className="grid gap-1.5">
          <Wanted value={value} onChange={onChange} form={form} required />
        </div>
      )}
    </div>
  );
}

/** The word or the number that a rule is about. */
export function Wanted({ value, onChange, problem, ...props }: { value: Rule; onChange: Props["onChange"]; problem?: string } & Omit<React.ComponentProps<"input">, "value" | "onChange">) {
  const id = useId();
  const isNumber = needs(value.rule) === "number";
  return (
    <>
      <Label htmlFor={id}>{isNumber ? "Number" : "Word"}</Label>
      <Input
        // One of the browser's own for numbers, because each language has its way to write decimals. Without
        // inputMode="decimal", for which an iPhone shows no minus.
        key={isNumber ? "number" : "word"}
        id={id}
        {...(isNumber ? { type: "number", step: "any" } : { type: "text", dir: "auto", maxLength: 100 })}
        value={value.wanted ?? ""}
        onChange={(event) => onChange({ ...value, wanted: event.target.value })}
        autoComplete="off"
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-problem` : undefined}
        {...props}
      />
      <FormError id={`${id}-problem`}>{problem}</FormError>
    </>
  );
}
