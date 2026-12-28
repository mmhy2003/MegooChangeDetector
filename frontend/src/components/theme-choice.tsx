"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useId, useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";

const CHOICES = [
  { value: "system", label: "Device", icon: Monitor },
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

const never = () => () => {};

/** `compact`: only icons, for the menu. On top of each other, or side by side in the full menu. */
export function ThemeChoice({ compact = false }: { compact?: boolean }) {
  const name = useId(); // buttons with the same name would be one group, and there can be two of these in a page
  const { theme, setTheme } = useTheme();
  // The server can't know the choice, so nothing is marked until the browser takes over.
  const inBrowser = useSyncExternalStore(never, () => true, () => false);

  return (
    <fieldset>
      <legend className={compact ? "sr-only" : "mb-1.5 text-sm font-medium"}>Appearance</legend>
      <div
        className={cn(
          "grid gap-1 rounded-lg border bg-background p-1",
          compact ? "full:grid-cols-3" : "grid-cols-[repeat(auto-fit,minmax(4.4rem,1fr))]",
        )}
      >
        {CHOICES.map(({ value, label, icon: Icon }) => (
          <label
            key={value}
            title={compact ? label : undefined}
            className="relative flex min-h-11 cursor-pointer flex-col items-center justify-center gap-0.5 rounded-md px-1 py-1.5 text-sm text-muted-foreground has-checked:bg-card dark:has-checked:bg-secondary has-checked:font-semibold has-checked:text-foreground has-checked:shadow-sm has-focus-visible:outline-2 sm:flex-row sm:gap-2"
          >
            <input
              type="radio"
              name={name}
              value={value}
              checked={inBrowser && theme === value}
              onChange={() => setTheme(value)}
              className="absolute inset-0 cursor-pointer appearance-none rounded-md outline-none"
            />
            <Icon className="size-4" aria-hidden="true" />
            <span className={compact ? "sr-only" : undefined}>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
