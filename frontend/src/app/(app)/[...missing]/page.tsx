import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "This page doesn't exist" };

/** Every address without a page of its own. Otherwise Next.js would answer, without our menu and look. */
export default async function MissingPage() {
  await requireSignedIn();
  notFound();
}
