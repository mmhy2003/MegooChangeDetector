"use client";

import { useEffect } from "react";

import { sendAgain } from "@/lib/push";

/** Signing in again on a device brings its alerts back. */
export function KeepAlerts() {
  useEffect(() => void sendAgain(), []);
  return null;
}
