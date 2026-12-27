let wanted = false;

/** Call before going to another page because this one is gone, such as after deleting something. */
export function focusHeadingNext(): void {
  wanted = true;
}

/** Whether the page that has just opened should get the focus on its heading. */
export function takeFocusWish(): boolean {
  const was = wanted;
  wanted = false;
  return was;
}
