/**
 * The cookie for a collapsed menu, on this device. A cookie and not localStorage, because the server has to know:
 * otherwise the full menu is drawn first, and the page jumps.
 */
export const NARROW_MENU = "narrow-menu";

/** A year. proxy.ts starts it again with each page, because Safari forgets after a week what a script has stored. */
export const NARROW_MENU_SECONDS = 60 * 60 * 24 * 365;
