"use client";

import { useRouter } from "next/navigation";

import { LoginFields } from "@/components/login-fields";
import { Form, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Login } from "@/lib/types";

export function NewLoginForm() {
  const router = useRouter();
  const { problem, sending, onSubmit } = useSend(async ({ name, sign_in_url }) => {
    const { id } = await api<Login>("/api/logins", { method: "POST", body: { name, sign_in_url } });
    router.push(`/logins/${id}/sign-in`);
  });
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid max-w-md gap-4 px-4 pb-8 sm:px-6">
      <LoginFields />
      <p className="text-sm text-muted-foreground">
        You sign in yourself on the next screen. Your session is stored encrypted on your own server.
      </p>
      <ProblemMessage />
      <Button type="submit" disabled={sending}>
        Open the site
      </Button>
    </Form>
  );
}
