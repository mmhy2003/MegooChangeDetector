"use client";

import { FormError, HiddenUsername, PasswordField, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

export function SignInForm({ next }: { next: string }) {
  const { error, sending, onSubmit } = useSend(async ({ password }) => {
    await api("/api/account/sign-in", { method: "POST", body: { password } });
    leaveFor(next);
  });
  return (
    <form onSubmit={onSubmit} className="grid gap-5">
      <HiddenUsername />
      <PasswordField label="Password" name="password" autoComplete="current-password" autoFocus />
      <FormError>{error}</FormError>
      <Button type="submit" disabled={sending}>
        Sign in
      </Button>
      <p className="text-sm text-muted-foreground">
        Forgotten it? Run <code>make reset-password</code> on the server.
      </p>
    </form>
  );
}
