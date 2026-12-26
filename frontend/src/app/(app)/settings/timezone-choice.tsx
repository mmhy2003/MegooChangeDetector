"use client";

import { useId, useState } from "react";

import { FormError } from "@/components/form";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api, ApiError } from "@/lib/api";

export function TimezoneChoice({ current, timezones }: { current: string; timezones: string[] }) {
  const id = useId();
  const [timezone, setTimezone] = useState(current);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string>();

  async function choose(choice: string) {
    setTimezone(choice);
    setSaved(false);
    setError(undefined);
    try {
      await api("/api/account", { method: "PATCH", body: { timezone: choice } });
      setSaved(true);
    } catch (problem) {
      setTimezone(timezone);
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    }
  }

  return (
    <div className="grid gap-1.5">
      <div className="flex justify-between">
        <Label htmlFor={id}>Time zone</Label>
        <span role="status" className="text-sm text-muted-foreground">
          {saved && "Saved"}
        </span>
      </div>
      <select
        id={id}
        value={timezone}
        onChange={(event) => choose(event.target.value)}
        className={SELECT}
      >
        {timezones.map((name) => (
          <option key={name} value={name}>
            {name.replaceAll("_", " ")}
          </option>
        ))}
      </select>
      <FormError>{error}</FormError>
    </div>
  );
}
