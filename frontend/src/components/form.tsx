"use client";

import { Eye, EyeOff } from "lucide-react";
import { useId, useRef, useState, type ComponentProps, type ReactNode, type SubmitEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";

/** Sends a form once at a time and keeps what went wrong. What was typed stays. */
export function useSend(send: (values: Record<string, string>, form: HTMLFormElement) => Promise<void>) {
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);
  const busy = useRef(false); // a double tap is faster than React

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    const form = event.currentTarget;
    busy.current = true;
    setSending(true);
    setError(undefined);
    try {
      await send(Object.fromEntries(new FormData(form)) as Record<string, string>, form);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    } finally {
      busy.current = false;
      setSending(false);
    }
  }
  return { error, sending, onSubmit };
}

export function FormError({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm text-attention-surface-foreground">
      {children}
    </p>
  );
}

export function Field({ label, hint, ...props }: { label: string; hint?: ReactNode } & ComponentProps<"input">) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
      {hint && <Hint id={`${id}-hint`}>{hint}</Hint>}
    </div>
  );
}

export function PasswordField({ label, hint, ...props }: { label: string; hint?: ReactNode } & ComponentProps<"input">) {
  const id = useId();
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Input
          id={id}
          type={shown ? "text" : "password"}
          aria-describedby={hint ? `${id}-hint` : undefined}
          className="pr-12"
          autoCapitalize="none"
          spellCheck={false}
          required
          {...props}
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="absolute inset-y-0 right-0 text-muted-foreground"
          aria-label={shown ? "Hide password" : "Show password"}
          onClick={() => setShown(!shown)}
        >
          <Icon className="size-5" aria-hidden="true" />
        </Button>
      </div>
      {hint && <Hint id={`${id}-hint`}>{hint}</Hint>}
    </div>
  );
}

/** There's no username, but password managers save a password properly only next to one. */
export function HiddenUsername() {
  return <input type="text" name="username" autoComplete="username" value="megoo" readOnly hidden />;
}

function Hint({ id, children }: { id: string; children: ReactNode }) {
  return (
    <p id={id} className="text-sm text-muted-foreground">
      {children}
    </p>
  );
}
