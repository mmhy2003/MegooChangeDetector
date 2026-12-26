"use client";

import { useEffect } from "react";

/** Browsers only offer service workers on secure addresses. Without one, the app just can't open offline. */
export function ServiceWorker() {
  useEffect(() => {
    navigator.serviceWorker?.register("/sw.js", { updateViaCache: "none" }).catch(() => {});
  }, []);
  return null;
}
