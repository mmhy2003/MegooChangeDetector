// Folded Galaxy Folds, a common phone, an unfolded Fold, and a laptop.
export const SIZES = {
  "280": { width: 280, height: 653 },
  "344": { width: 344, height: 882 },
  "390": { width: 390, height: 844 },
  "720": { width: 720, height: 800 },
  "1280": { width: 1280, height: 720 },
};
export const SIGNED_IN = "/tmp/signed-in.json";

/** Low windows as well: a folded Fold and a phone, held sideways. */
export const ALL_SIZES = { ...SIZES, "653 × 280": { width: 653, height: 280 }, "844 × 390": { width: 844, height: 390 } };

/** What every-screen.setup.ts has made. */
export const SHOWN = "/tmp/shown.json";
export type Shown = { long: string; arabic: string; change: string; login: string; looks: string; lookDifferent: string; api: string };
