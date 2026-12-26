import type { Metadata } from "next";

import { NewLoginForm } from "@/app/(app)/logins/new/new-login-form";
import { PageHeader } from "@/components/page-header";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "New login" };

export default async function NewLoginPage() {
  await requireSignedIn();
  return (
    <>
      <PageHeader title="New login" back="/logins" />
      <NewLoginForm />
    </>
  );
}
