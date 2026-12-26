"use client";

import { useEffect } from "react";

import { api } from "@/lib/api";

/** Once it's on the screen, it's been seen. The news of it updates the list. */
export function MarkRead({ id, read }: { id: string; read: boolean }) {
  useEffect(() => {
    if (!read) api(`/api/changes/${id}/read`, { method: "POST" }).catch(() => {});
  }, [id, read]);
  return null;
}
