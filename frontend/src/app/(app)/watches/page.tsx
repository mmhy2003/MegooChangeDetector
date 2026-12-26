import { Eye } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Watches" };

export default function WatchesPage() {
  return (
    <>
      <PageHeader title="Watches" />
      <EmptyState icon={Eye} title="Nothing to watch yet">
        Pages you&apos;re watching will be listed here.
      </EmptyState>
    </>
  );
}
