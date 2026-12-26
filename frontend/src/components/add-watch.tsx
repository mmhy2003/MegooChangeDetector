import { Plus } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";

/** For the header, where there's only room for the word on a wide screen. */
export function AddWatchLink() {
  return (
    <Button asChild variant="ghost" className="-my-1 max-lg:size-11 max-lg:px-0">
      <Link href="/watches/new" aria-label="Add a watch">
        <Plus className="size-5" aria-hidden="true" />
        <span className="max-lg:hidden">Add a watch</span>
      </Link>
    </Button>
  );
}
