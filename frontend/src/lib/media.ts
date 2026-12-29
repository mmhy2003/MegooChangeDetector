import type { PathPart, Rule, ShowAs } from "@/lib/types";

/** Pictures, videos and sounds at the addresses in an API's answer. As in backend/app/fetching/media.py. */

const ENDINGS: Record<string, ShowAs> = {};
for (const ending of "jpg jpeg png webp gif avif bmp".split(" ")) ENDINGS[ending] = "picture";
for (const ending of "mp4 m4v webm mov ogv".split(" ")) ENDINGS[ending] = "video";
for (const ending of "mp3 m4a aac ogg oga opus wav flac".split(" ")) ENDINGS[ending] = "sound";
// They say clearly that it's something else, whatever the value is called.
const OTHERS = new Set("svg m3u8 mpd html htm pdf php".split(" "));
const NAMES: Record<string, ShowAs> = { video: "video", audio: "sound" };
for (const name of "avatar icon image img logo photo pic picture thumb thumbnail".split(" ")) NAMES[name] = "picture";
const LONGEST_ADDRESS = 4000;
const LONGEST_NAME = 80;

const pathOf = (url: string) => url.trim().split(/[?#]/)[0];
const lastOf = (url: string) => pathOf(url).split("/").at(-1)!;
const endingOf = (url: string) => /\.([a-z0-9]+)$/i.exec(lastOf(url))?.[1].toLowerCase() ?? "";

export const hasEnding = (url: string) => endingOf(url) in ENDINGS;

export function isAddress(text: string): boolean {
  const url = text.trim();
  if (url.length > LONGEST_ADDRESS || /\s/.test(url)) return false;
  if (url.startsWith("/") && !url.startsWith("//")) return hasEnding(url);
  if (!/^(https?:)?\/\/[^/?#]/i.test(url)) return false;
  try {
    const { username, password } = new URL(url, "https://a.example");
    return !username && !password;
  } catch {
    return false;
  }
}

/** What to show it as. `name` is what the answer calls it. */
export function suggest(text: string, name: string): ShowAs {
  if (!isAddress(text)) return "text";
  const ending = endingOf(text);
  if (ending in ENDINGS) return ENDINGS[ending];
  if (OTHERS.has(ending)) return "text";
  const words = name.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase().split(/[^a-z]+/);
  return words.map((word) => NAMES[word]).find(Boolean) ?? "text";
}

export const nameIn = (path: PathPart[]) => path.reduce((last, part) => ("name" in part ? part.name : last), "");

/** For the user. */
export function fileName(url: string): string {
  const name = hasEnding(url) ? lastOf(url) : pathOf(url).replace(/^([a-z]+:)?\/\//i, "").replace(/\/+$/, "");
  try {
    return decodeURIComponent(name).slice(0, LONGEST_NAME);
  } catch {
    return name.slice(0, LONGEST_NAME);
  }
}

const rule = (code: Rule["rule"]): Rule => ({ rule: code, wanted: null, point: null });

/** When to tell about it, the usual one first. */
export const rulesForMedia = (type: ShowAs): Rule[] => [rule(type === "picture" ? "replaced" : "other_file"), rule("gone")];
