"use client";

import { usePathname } from "next/navigation";
import { useEffect } from "react";

import { takeFocusWish } from "@/lib/focus-heading";

/** What had the focus is gone after something was deleted. Then keyboards and screen readers go on at the heading. */
export function FocusHeading() {
  const path = usePathname();
  useEffect(() => {
    if (takeFocusWish()) document.querySelector<HTMLElement>("#content h1")?.focus();
  }, [path]);
  return null;
}
