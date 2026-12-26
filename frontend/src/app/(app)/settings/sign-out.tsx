"use client";

import { LogOut } from "lucide-react";

import { FormError, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

export function SignOut() {
  const { error, sending, onSubmit } = useSend(async () => {
    await api("/api/account/sign-out", { method: "POST" });
    leaveFor("/sign-in");
  });
  return (
    <form onSubmit={onSubmit} className="grid gap-4">
      <FormError>{error}</FormError>
      <Button type="submit" variant="outline" disabled={sending}>
        <LogOut aria-hidden="true" />
        Sign out
      </Button>
    </form>
  );
}
