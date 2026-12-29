import { useId, type ReactNode } from "react";

import { Field } from "@/components/form";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import type { AiModel, Watch } from "@/lib/types";

const UNITS = { minutes: 1, hours: 60, days: 60 * 24 };
type Unit = keyof typeof UNITS;

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const AS_IN_SETTINGS = { "": "As in Settings", on: "On", off: "Off" };
const fromChoice = (value: string) => (value ? value === "on" : null);
const toChoice = (on?: boolean | null) => (on == null ? "" : on ? "on" : "off");

function interval(minutes: number): [number, Unit] {
  const unit = (["days", "hours", "minutes"] as const).find((u) => minutes % UNITS[u] === 0)!;
  return [minutes / UNITS[unit], unit];
}

type Props = {
  watch?: Watch;
  models: AiModel[];
  ai: string; // the id of a model, "off", or "" for as in Settings
  onAi: (ai: string) => void;
  name: string;
  onName: (name: string) => void;
  hint: string; // what it's called without a name
  children?: ReactNode;
};

/** What every watch has, whatever it watches. */
export function MoreOptions({ watch, models, ai, onAi, name, onName, hint, children }: Props) {
  const [every, unit] = interval(watch?.every_minutes ?? 60);
  return (
    <details className="group rounded-lg border bg-card">
      <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 font-medium outline-offset-2 focus-visible:outline-2">
        More options
      </summary>
      <div className="grid gap-5 border-t p-3">
        <Field label="Name of the watch" value={name} onChange={(event) => onName(event.target.value)} maxLength={100} hint={hint} />
        <div className="grid grid-cols-2 gap-2">
          <Field label="Check every" name="every" type="number" inputMode="numeric" min={1} required defaultValue={every} problems={["too_often"]} />
          <Choice label="Unit" name="unit" defaultValue={unit} options={{ minutes: "minutes", hours: "hours", days: "days" }} />
        </div>
        <fieldset className="grid gap-2">
          <legend className="mb-1.5 text-sm font-medium">Only between these hours</legend>
          <div className="grid grid-cols-2 gap-2">
            <Field label="From" name="from" type="time" defaultValue={watch?.active_from ?? ""} />
            <Field label="Until" name="until" type="time" defaultValue={watch?.active_to ?? ""} />
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">Only on these days</legend>
          <div className="grid grid-cols-2 gap-x-3 sm:grid-cols-4">
            {DAYS.map((day, i) => (
              <Check key={day} label={day} name="day" value={i} defaultChecked={watch?.active_days.includes(i)} />
            ))}
          </div>
        </fieldset>
        <div className="grid grid-cols-2 gap-2">
          <Choice label="App alerts" name="push" defaultValue={toChoice(watch?.push)} options={AS_IN_SETTINGS} />
          <Choice label="Telegram" name="telegram" defaultValue={toChoice(watch?.telegram)} options={AS_IN_SETTINGS} />
        </div>
        <Field label="Tags" name="tags" defaultValue={watch?.tags.join(", ")} hint="Separated by commas." autoComplete="off" />
        {models.length > 0 && (
          <Choice
            label="AI"
            value={ai}
            onChange={(event) => onAi(event.target.value)}
            options={{ "": "As in Settings", ...Object.fromEntries(models.map(({ id, name }) => [id, name])), off: "Off, tell me about every change" }}
          />
        )}
        {children}
      </div>
    </details>
  );
}

/** What was chosen there, as the API takes it. */
export function optionsFrom(values: Record<string, string>, form: HTMLFormElement) {
  const days = new FormData(form).getAll("day").map(Number);
  return {
    tags: values.tags.split(","),
    every_minutes: Math.round(Number(values.every) * UNITS[values.unit as Unit]),
    active_from: values.from || null,
    active_to: values.until || null,
    active_days: days.length === 7 ? [] : days,
    push: fromChoice(values.push),
    telegram: fromChoice(values.telegram),
  };
}

export function Check({ label, ...props }: { label: string } & React.ComponentProps<"input">) {
  return (
    <label className="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm">
      <input type="checkbox" className="size-5 shrink-0 accent-primary outline-offset-2 focus-visible:outline-2" {...props} />
      {label}
    </label>
  );
}

export function Choice({ label, options, ...props }: { label: string; options: Record<string, string> } & React.ComponentProps<"select">) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} className={SELECT} {...props}>
        {Object.entries(options).map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}
