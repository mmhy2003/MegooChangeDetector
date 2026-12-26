"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Field, Form, FormError, PasswordField, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import type { Login } from "@/lib/types";

const CHOICES = {
  ask: ["Ask me", "You get an alert, and sign in again yourself."],
  automatic: ["Sign in for me", "The app tries once. If the site asks for a code, it asks you."],
} as const;

export function WhenItExpires({ login }: { login: Login }) {
  const { busy, error, act } = useAction();
  const [choice, setChoice] = useState<keyof typeof CHOICES>(login.automatic === "off" && !login.automatic_message ? "ask" : "automatic");
  const address = `/api/logins/${login.id}/automatic`;

  function choose(chosen: keyof typeof CHOICES) {
    setChoice(chosen);
    if (chosen === "ask" && (login.automatic !== "off" || login.automatic_message)) {
      void act(() => api(address, { method: "DELETE" }));
    }
  }

  return (
    <section className="grid gap-3">
      <fieldset disabled={busy} className="grid gap-2">
        <legend className="mb-2 font-semibold">When the session expires</legend>
        {Object.entries(CHOICES).map(([value, [label, text]]) => (
          <label
            key={value}
            className="flex min-h-11 cursor-pointer gap-3 rounded-lg border bg-card p-3 text-sm has-checked:border-primary has-focus-visible:outline-2"
          >
            <input
              type="radio"
              name="when_expired"
              value={value}
              checked={choice === value}
              onChange={() => choose(value as keyof typeof CHOICES)}
              className="mt-0.5 size-5 shrink-0 accent-primary outline-none"
            />
            <span className="grid gap-0.5">
              <span className="font-medium">{label}</span>
              <span className="text-muted-foreground">{text}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <FormError>{error}</FormError>
      {choice === "automatic" &&
        (login.automatic === "trying" ? (
          <p role="status">Trying it now…</p>
        ) : login.automatic === "on" ? (
          <p className="text-sm wrap-anywhere">
            Signs in as <span className="font-medium">{login.username}</span>. To change the password, choose “Ask me” first.
          </p>
        ) : (
          <Details address={address} message={login.automatic_message} />
        ))}
    </section>
  );
}

function Details({ address, message }: { address: string; message: string | null }) {
  const router = useRouter();
  const { problem, sending, onSubmit } = useSend(async ({ site_username, site_password }) => {
    await api(address, { method: "PUT", body: { username: site_username, password: site_password } });
    router.refresh();
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-4">
      <FormError>{message}</FormError>
      {/* Not to be filled in with the password of this app. */}
      <Field label="Username" name="site_username" required autoComplete="off" autoCapitalize="none" spellCheck={false} />
      <PasswordField label="Password" name="site_password" autoComplete="off" hint="Stored encrypted. It can be replaced, but nobody can read it here." />
      <ProblemMessage />
      <Button type="submit" variant="outline" disabled={sending}>
        Try it
      </Button>
    </Form>
  );
}
