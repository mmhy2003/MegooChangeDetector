import { Lock } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Logins" };

export default function LoginsPage() {
  return (
    <>
      <PageHeader title="Logins" />
      <EmptyState icon={Lock} title="No saved logins">
        Sign in to a site once, and your watches can use it.
      </EmptyState>
    </>
  );
}
