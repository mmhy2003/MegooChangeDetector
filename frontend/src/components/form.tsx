"use client";

import { Eye, EyeOff } from "lucide-react";
import { createContext, useContext, useId, useRef, useState, type ComponentProps, type ReactNode, type SubmitEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";

type Problem = { id: string; code: string; message: string };

/** Lets a field know that it is the one with the problem. */
const FormProblem = createContext<Problem | undefined>(undefined);

/** Sends a form once at a time and keeps what went wrong. What was typed stays. */
export function useSend(send: (values: Record<string, string>, form: HTMLFormElement) => Promise<void>) {
  const id = useId();
  const [problem, setProblem] = useState<Problem>();
  const [sending, setSending] = useState(false);
  const busy = useRef(false); // a double tap is faster than React

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    const form = event.currentTarget;
    busy.current = true;
    setSending(true);
    setProblem(undefined);
    try {
      await send(Object.fromEntries(new FormData(form)) as Record<string, string>, form);
    } catch (error) {
      const { code, message } =
        error instanceof ApiError ? error : { code: "unexpected", message: "Something went wrong. Try again." };
      setProblem({ id, code, message });
    } finally {
      busy.current = false;
      setSending(false);
    }
  }
  return { problem, sending, onSubmit };
}

export function Form({ problem, children, ...props }: { problem?: Problem } & ComponentProps<"form">) {
  return (
    <FormProblem value={problem}>
      <form {...props}>{children}</form>
    </FormProblem>
  );
}

/** Where a problem with the whole form or one of its fields is shown. */
export function ProblemMessage() {
  const problem = useContext(FormProblem);
  return <FormError id={problem?.id}>{problem?.message}</FormError>;
}

/** What a field needs to be linked to its hint, and to the problem if it's about this field. */
function useDescription(id: string, hint: ReactNode, problemCodes: string[]) {
  const problem = useContext(FormProblem);
  const wrong = problem !== undefined && problemCodes.includes(problem.code);
  return {
    "aria-invalid": wrong || undefined,
    "aria-describedby": [wrong && problem.id, hint && `${id}-hint`].filter(Boolean).join(" ") || undefined,
  };
}

export function FormError({ id, children }: { id?: string; children?: ReactNode }) {
  if (!children) return null;
  return (
    <p
      id={id}
      role="alert"
      className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm text-attention-surface-foreground"
    >
      {children}
    </p>
  );
}

type FieldProps = {
  label: string;
  hint?: ReactNode;
  /** Codes of API errors that are about this field. */
  problems?: string[];
} & ComponentProps<"input">;

export function Field({ label, hint, problems = [], ...props }: FieldProps) {
  const id = useId();
  const description = useDescription(id, hint, problems);
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} {...description} {...props} />
      {hint && <Hint id={`${id}-hint`}>{hint}</Hint>}
    </div>
  );
}

export function PasswordField({ label, hint, problems = [], ...props }: FieldProps) {
  const id = useId();
  const description = useDescription(id, hint, problems);
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Input
          id={id}
          type={shown ? "text" : "password"}
          {...description}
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
