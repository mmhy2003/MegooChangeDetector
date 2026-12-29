import Link from "next/link";
import { useId, type ReactNode } from "react";

import { Label } from "@/components/ui/label";
import type { AiModel } from "@/lib/types";

type Props = {
  models: AiModel[];
  isOff: boolean; // for this watch
  canAsk: boolean; // AI works at the moment
  value: string;
  onChange: (value: string) => void;
  children?: ReactNode; // next to it
};

/** What matters to the user, in their own words. Without a model it says where to add one. */
export function WishField({ models, isOff, canAsk, value, onChange, children }: Props) {
  const id = useId();
  if (models.length === 0)
    return (
      <p className="text-sm text-muted-foreground">
        Want to describe in words what matters? Add an AI model in{" "}
        <Link href="/settings/ai" className="font-medium text-foreground underline underline-offset-4">
          Settings
        </Link>
        .
      </p>
    );
  if (isOff) return null;
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>What matters to you, in your own words</Label>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
        <textarea
          id={id}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder="the price falls below 500"
          aria-describedby={`${id}-hint`}
          maxLength={500}
          rows={2}
          dir="auto"
          className="min-h-11 w-full min-w-0 rounded-lg border border-input bg-card px-3 py-2 text-base outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        />
        {children}
      </div>
      <p id={`${id}-hint`} className="text-sm text-muted-foreground">
        AI uses this for parts where you want to hear about changes or new entries. Leave it empty to hear about all of them.
        {!canAsk && " AI isn't working at the moment, so you hear about every change anyway."}
      </p>
    </div>
  );
}
