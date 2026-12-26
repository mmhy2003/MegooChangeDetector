import { Lock } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Logins" };

export default async function LoginsPage() {
  await requireSignedIn();
  return (
    <>
      <PageHeader title="Logins" />
      <EmptyState icon={Lock} title="No saved logins">
        Sign in to a site once, and your watches can use it.
      </EmptyState>
    </>
  );
}
