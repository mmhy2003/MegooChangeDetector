"use client";

import { useState } from "react";

import { Field, Form, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

export function AppAddress({ current }: { current: string | null }) {
  const [saved, setSaved] = useState(false);
  const { problem, sending, onSubmit } = useSend(async ({ address }) => {
    setSaved(false);
    await api("/api/account", { method: "PATCH", body: { app_address: address } });
    setSaved(true);
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-3">
      <Field
        label="Address of this app"
        name="address"
        defaultValue={current ?? ""}
        placeholder="https://changes.example.com"
        hint="Alerts in Telegram link to it."
        problems={["unusable_app_address"]}
        inputMode="url"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
      />
      <ProblemMessage />
      <p role="status" className="text-sm empty:hidden">
        {saved && "Saved"}
      </p>
      <Button type="submit" variant="outline" disabled={sending}>
        Save address
      </Button>
    </Form>
  );
}
