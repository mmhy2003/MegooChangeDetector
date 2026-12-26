"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { listenForNews } from "@/lib/news";

const AT_MOST_EVERY = 1000;

/** Shows what's new without reloading. Leaves the page alone while a form has unsaved input. */
export function LiveUpdates() {
  const router = useRouter();
  useEffect(() => {
    let last = 0;
    let planned: ReturnType<typeof setTimeout> | undefined;
    const refresh = () => {
      planned = undefined;
      if (document.querySelector("[data-unsaved]")) return;
      last = Date.now();
      router.refresh();
    };
    const stop = listenForNews(({ kind }) => {
      if (kind !== "preview") planned ??= setTimeout(refresh, Math.max(0, last + AT_MOST_EVERY - Date.now()));
    });
    return () => {
      stop();
      clearTimeout(planned);
    };
  }, [router]);
  return null;
}
