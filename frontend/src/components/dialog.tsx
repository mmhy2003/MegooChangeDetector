import { useId, type ReactNode, type RefObject } from "react";

/** A question in front of everything else. Open it with `showModal()`. The browser gives the focus back afterwards. */
export function Dialog({ ref, title, children }: { ref: RefObject<HTMLDialogElement | null>; title: string; children: ReactNode }) {
  const titleId = useId();
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className="m-auto max-h-[calc(100dvh-2rem)] w-[min(24rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border bg-card p-4 text-card-foreground shadow-xl backdrop:bg-black/50"
    >
      <h2 id={titleId} className="line-clamp-4 font-semibold wrap-anywhere">
        {title}
      </h2>
      {children}
    </dialog>
  );
}
