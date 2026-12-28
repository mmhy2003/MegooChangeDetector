"use client";

import { useId, useState } from "react";

import { FormError } from "@/components/form";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api, ApiError } from "@/lib/api";

type Value = string | number;
type Props = { label: string; name: string; current: Value; options: { value: Value; text: string }[] };

/** A setting that is saved as soon as it's chosen. */
export function PreferenceChoice({ label, name, current, options }: Props) {
  const id = useId();
  const [value, setValue] = useState(current);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string>();

  async function choose(chosen: string) {
    const next = options.find((option) => String(option.value) === chosen)!.value;
    setValue(next);
    setSaved(false);
    setError(undefined);
    try {
      await api("/api/account", { method: "PATCH", body: { [name]: next } });
      setSaved(true);
    } catch (problem) {
      setValue(value);
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    }
  }

  return (
    <div className="grid gap-1.5">
      <div className="flex justify-between">
        <Label htmlFor={id}>{label}</Label>
        <span role="status" className="text-sm text-muted-foreground">
          {saved && "Saved"}
        </span>
      </div>
      <select id={id} value={value} onChange={(event) => choose(event.target.value)} className={SELECT}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.text}
          </option>
        ))}
      </select>
      <FormError>{error}</FormError>
    </div>
  );
}
