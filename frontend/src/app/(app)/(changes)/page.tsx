import type { Metadata } from "next";

import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Changes" };

/** The list itself is in the layout, so that it stays when a change is opened. */
export default async function ChangesPage() {
  await requireSignedIn();
  return <p className="p-6 pt-24 text-center text-muted-foreground">Choose a change to see it here.</p>;
}
