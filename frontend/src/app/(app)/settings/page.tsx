import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { ThemeChoice } from "@/components/theme-choice";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" />
      <div className="max-w-md px-4 sm:px-6">
        <ThemeChoice />
      </div>
    </>
  );
}
