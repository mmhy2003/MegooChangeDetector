"use client";

import { Field, Form, HiddenUsername, PasswordField, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

async function createAccount(code: string, password: string) {
  const create = (timezone: string) =>
    api("/api/account/setup", { method: "POST", body: { code, password, timezone } });
  try {
    await create(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  } catch (error) {
    // A browser can use a newer name than the server knows. It can be changed in Settings.
    if (!(error instanceof ApiError && error.code === "unknown_timezone")) throw error;
    await create("UTC");
  }
}

export function SetupForm() {
  const { problem, sending, onSubmit } = useSend(async ({ code, password }) => {
    await createAccount(code, password);
    leaveFor("/");
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-5">
      <HiddenUsername />
      <Field
        label="Setup code"
        name="code"
        problems={["wrong_code"]}
        required
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
        placeholder="ABCD-EFGH"
        hint={
          <>
            Shown when you ran <code>make up</code>. You can also find it with <code>make logs</code>.
          </>
        }
      />
      <PasswordField label="Password" name="password" problems={["weak_password"]} autoComplete="new-password" hint="At least 10 characters." />
      <ProblemMessage />
      <Button type="submit" disabled={sending}>
        Create account
      </Button>
      <p className="text-sm text-muted-foreground">
        You&apos;re responsible for respecting the terms of the sites you watch.
      </p>
    </Form>
  );
}
