import type { Metadata } from "next";

import { PasswordForm } from "@/app/(app)/settings/account/password-form";
import { SignOut } from "@/app/(app)/settings/account/sign-out";
import { SectionPage } from "@/app/(app)/settings/section-page";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Account" };

export default async function AccountPage() {
  await requireSignedIn();
  return (
    <SectionPage title="Account">
      <PasswordForm />
      <SignOut />
    </SectionPage>
  );
}
