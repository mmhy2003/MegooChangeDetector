"use client";

import { LogOut } from "lucide-react";

import { Form, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

export function SignOut() {
  const { problem, sending, onSubmit } = useSend(async () => {
    await api("/api/account/sign-out", { method: "POST" });
    leaveFor("/sign-in");
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-4">
      <ProblemMessage />
      <Button type="submit" variant="outline" disabled={sending}>
        <LogOut aria-hidden="true" />
        Sign out
      </Button>
    </Form>
  );
}
