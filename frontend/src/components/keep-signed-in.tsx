"use client";

import { useEffect } from "react";

import { api } from "@/lib/api";

/** Asking for the status starts the 90 days of a sign-in again. */
export function KeepSignedIn() {
  useEffect(() => {
    api("/api/account/status").catch(() => {}); // the next action will say what's wrong
  }, []);
  return null;
}
