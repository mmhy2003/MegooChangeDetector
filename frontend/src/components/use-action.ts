import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError } from "@/lib/api";

/** Does one thing at a time after a tap, then shows what's new on the page. Keeps what went wrong. */
export function useAction() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function act(work: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(undefined);
    try {
      await work();
      return true;
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
      return false;
    } finally {
      setBusy(false);
      router.refresh();
    }
  }
  return { busy, error, act };
}
