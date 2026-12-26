"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Form, ProblemMessage, useSend } from "@/components/form";
import { LoginFields } from "@/components/login-fields";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Login } from "@/lib/types";

export function EditLogin({ login }: { login: Login }) {
  const router = useRouter();
  const [saved, setSaved] = useState(false);
  const { problem, sending, onSubmit } = useSend(async ({ name, sign_in_url }) => {
    setSaved(false);
    await api(`/api/logins/${login.id}`, { method: "PATCH", body: { name, sign_in_url } });
    setSaved(true);
    router.refresh();
  });
  return (
    <details className="group rounded-lg border bg-card">
      <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 font-medium outline-offset-2 focus-visible:outline-2">
        Name and address
      </summary>
      <Form problem={problem} onSubmit={onSubmit} className="grid gap-4 border-t p-3">
        <LoginFields name={login.name} address={login.sign_in_url} />
        <ProblemMessage />
        <p role="status" className="text-sm empty:hidden">
          {saved && "Saved"}
        </p>
        <Button type="submit" variant="outline" disabled={sending}>
          Save
        </Button>
      </Form>
    </details>
  );
}
