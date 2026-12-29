import { useEffect, useRef } from "react";

/** A dialog that is open for as long as it's there. Escape and going back close it, and nothing else on the way. */
export function useDialog(onClose: () => void) {
  const dialog = useRef<HTMLDialogElement>(null);
  const latest = useRef(onClose);
  useEffect(() => void (latest.current = onClose));
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    // Going back should lead to the form, and not away from it.
    window.history.pushState(null, "");
    let wentBack = false;
    const goBack = () => {
      wentBack = true;
      element.close();
    };
    const closed = () => {
      if (!wentBack) {
        window.removeEventListener("popstate", goBack);
        window.history.back();
      }
      latest.current();
    };
    window.addEventListener("popstate", goBack);
    element.addEventListener("close", closed);
    return () => {
      window.removeEventListener("popstate", goBack);
      element.removeEventListener("close", closed);
    };
  }, []);
  return dialog;
}
