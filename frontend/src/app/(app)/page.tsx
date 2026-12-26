import { Activity } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Changes" };

export default async function ChangesPage() {
  await requireSignedIn();
  return (
    <>
      <PageHeader title="Changes" />
      <EmptyState icon={Activity} title="No changes yet">
        When a page you&apos;re watching changes, it shows up here.
      </EmptyState>
    </>
  );
}
