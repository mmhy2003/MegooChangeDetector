import { SearchX } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="mx-auto flex max-w-sm flex-col items-center gap-2 px-6 py-24 text-center">
      <SearchX className="mb-2 size-8 text-muted-foreground" aria-hidden="true" />
      <h1 className="text-lg font-semibold">This page doesn&apos;t exist</h1>
      <p className="mb-4 text-muted-foreground">It may have been deleted.</p>
      <Button asChild>
        <Link href="/">Go to Changes</Link>
      </Button>
    </div>
  );
}
