"use client";

import { Form, HiddenUsername, PasswordField, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { leaveFor } from "@/lib/leave";
import { forgetWhatWasSent } from "@/lib/push";

export function SignInForm({ next }: { next: string }) {
  const { problem, sending, onSubmit } = useSend(async ({ password }) => {
    await api("/api/account/sign-in", { method: "POST", body: { password } });
    forgetWhatWasSent();
    leaveFor(next);
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-5">
      <HiddenUsername />
      <PasswordField label="Password" name="password" problems={["wrong_password"]} autoComplete="current-password" autoFocus />
      <ProblemMessage />
      <Button type="submit" disabled={sending}>
        Sign in
      </Button>
      <p className="text-sm text-muted-foreground">
        Forgotten it? Run <code>make reset-password</code> on the server.
      </p>
    </Form>
  );
}
