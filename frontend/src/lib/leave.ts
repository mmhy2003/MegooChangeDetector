/** Loads a page from scratch, so that nothing from before signing in or out is left. */
export function leaveFor(address: string) {
  window.location.assign(address);
}
