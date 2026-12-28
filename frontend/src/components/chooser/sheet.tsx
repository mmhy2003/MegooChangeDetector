import { ChevronDown, ChevronUp } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";

import { Button } from "@/components/ui/button";

/** Where the focus goes after something was done, in this order. */
const NEXT = ["[data-first]", "input[type=radio][name^=rule]:checked", "[data-save]", "[data-start]"];

type Props = {
  label: string;
  folded: boolean;
  onFold: (folded: boolean) => void;
  /** Goes up with each thing done that takes its own button away. Then the top is shown, and gets the focus. */
  goesUp: number;
  unfold?: string; // what the button says that shows the choices again
  children: ReactNode;
};

/** What stands next to the page, or below it on a narrow screen, where it can be folded away. */
export function Sheet({ label, folded, onFold, goesUp, unfold, children }: Props) {
  const bodyId = useId();
  const body = useRef<HTMLDivElement>(null);
  const last = useRef(goesUp);
  useEffect(() => {
    if (last.current === goesUp) return;
    last.current = goesUp;
    body.current!.scrollTop = 0;
    NEXT.map((selector) => body.current!.querySelector<HTMLElement>(selector)).find(Boolean)?.focus();
  });
  // Something else is there now than when it was folded.
  useEffect(() => {
    if (unfold && !folded) body.current!.scrollTop = 0;
  }, [unfold, folded]);
  return (
    <section aria-label={label} className="flex max-h-[62dvh] min-h-0 flex-col border-t bg-card beside:max-h-none beside:border-t-0 beside:border-l">
      <Button type="button" variant="ghost" aria-expanded={!folded} aria-controls={bodyId} onClick={() => onFold(!folded)} className="w-full shrink-0 rounded-none beside:hidden">
        {folded ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
        {folded ? (unfold ?? "Show the choices") : "Show the page"}
      </Button>
      <div id={bodyId} ref={body} className={`grid min-h-0 content-start gap-4 overflow-y-auto p-3 pb-[max(env(safe-area-inset-bottom),0.75rem)] beside:p-4 ${folded ? "max-beside:hidden" : ""}`}>
        {children}
      </div>
    </section>
  );
}
