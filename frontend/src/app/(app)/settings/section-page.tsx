import type { ReactNode } from "react";

import { PageHeader } from "@/components/page-header";

/** One section of the settings. Level 2 is for when the list has the page's title. */
export function SectionPage({ title, level, children }: { title: string; level?: 1 | 2; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <PageHeader title={title} level={level} back="/settings" backOnlyOnPhones />
      <div className="grid max-w-md gap-6 px-4 pb-8 sm:px-6">{children}</div>
    </section>
  );
}
