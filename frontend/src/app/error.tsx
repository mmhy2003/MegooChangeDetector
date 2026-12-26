"use client";

import { CloudOff } from "lucide-react";

import { Button } from "@/components/ui/button";
import { NOT_ANSWERING } from "@/lib/not-answering";

export default function ErrorPage({ error, retry }: { error: unknown; retry: () => void }) {
  const notAnswering = (error as { digest?: string }).digest === NOT_ANSWERING;
  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col items-center justify-center gap-2 px-6 text-center">
      <CloudOff className="mb-2 size-8 text-muted-foreground" aria-hidden="true" />
      <h1 className="text-lg font-semibold">
        {notAnswering ? "The server isn't answering" : "Something went wrong"}
      </h1>
      <p className="mb-4 text-muted-foreground">
        {notAnswering ? "It may be starting up. Try again in a moment." : "Try again. If it keeps happening, reload the page."}
      </p>
      <Button onClick={retry}>Try again</Button>
    </main>
  );
}
