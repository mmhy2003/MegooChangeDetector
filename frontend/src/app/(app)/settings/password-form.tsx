"use client";

import { useState } from "react";

import { Form, HiddenUsername, PasswordField, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

export function PasswordForm() {
  const [changed, setChanged] = useState(false);
  const { problem, sending, onSubmit } = useSend(async (values, form) => {
    setChanged(false);
    await api("/api/account/password", { method: "POST", body: { current: values.current, new: values.new } });
    form.reset();
    setChanged(true);
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-4">
      <h2 className="font-semibold">Change password</h2>
      <HiddenUsername />
      <PasswordField label="Current password" name="current" problems={["wrong_password"]} autoComplete="current-password" />
      <PasswordField label="New password" name="new" problems={["weak_password"]} autoComplete="new-password" hint="At least 10 characters." />
      <ProblemMessage />
      <p role="status" className="text-sm empty:hidden">
        {changed && "Password changed. Your other devices are signed out."}
      </p>
      <Button type="submit" variant="outline" disabled={sending}>
        Change password
      </Button>
    </Form>
  );
}
