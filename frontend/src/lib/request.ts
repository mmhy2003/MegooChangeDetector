import type { Method, Watch } from "@/lib/types";

/** What is sent to an API. */

/** A header, or a parameter of the address. `isSaved`: the app has its value, and doesn't show it. It stays until
 * there's another one. */
export type EditedPair = { key: string; name: string; value: string; isSaved: boolean };
export type EditedRequest = { method: Method; body: string; headers: EditedPair[]; params: EditedPair[] };

export const newPair = (name = "", value = "", isSaved = false): EditedPair => ({ key: crypto.getRandomValues(new Uint32Array(2)).join("-"), name, value, isSaved });

export function requestFrom(saved: Watch["request"]): EditedRequest {
  const pairs = (names: string[] = []) => names.map((name) => newPair(name, "", true));
  return { method: saved?.method ?? "GET", body: saved?.body ?? "", headers: pairs(saved?.headers), params: pairs(saved?.params) };
}

/** As the API takes it. null is the value that it has already. */
export function toSend({ method, body, headers, params }: EditedRequest) {
  const pairs = (pairs: EditedPair[]) => pairs.filter(({ name, value }) => name.trim() || value.trim()).map(({ name, value, isSaved }) => ({ name, value: isSaved && !value ? null : value }));
  return { method, body, headers: pairs(headers), params: pairs(params) };
}

const SECRET = /^(access|api|app|auth|bearer|client|private|refresh|secret|session)?(key|token|secret|password|signature)$/;

const looksSecret = (name: string) =>
  name
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .toLowerCase()
    .split(/[^a-z]+/)
    .some((word) => SECRET.test(word));

function decode(text: string): string {
  try {
    return decodeURIComponent(text.replaceAll("+", " "));
  } catch {
    return text;
  }
}

/** Takes what looks like a key out of an address, where everybody could see it. The rest stays as it was typed. */
export function secretParams(url: string): { url: string; found: { name: string; value: string }[] } {
  const [, start, query, end] = /^([^?#]*)\??([^#]*)(.*)$/s.exec(url)!;
  const pairs = query.split("&").map((pair) => {
    const [name, ...value] = pair.split("=");
    return { pair, name: decode(name), value: decode(value.join("=")) };
  });
  const isFound = ({ name, value }: { name: string; value: string }) => value !== "" && looksSecret(name);
  const rest = pairs.filter((pair) => !isFound(pair)).map(({ pair }) => pair).join("&");
  return { url: start + (rest && `?${rest}`) + end, found: pairs.filter(isFound).map(({ name, value }) => ({ name, value })) };
}

function parse(url: string): URL | undefined {
  try {
    return new URL(/^[a-z][a-z0-9+.-]*:(?!\d)/i.test(url.trim()) ? url.trim() : `https://${url.trim()}`);
  } catch {
    return undefined;
  }
}

/** Whether what was entered for one address may be sent to the other, as in backend/app/fetching/request.py. */
export function sameSite(old: string, now: string): boolean {
  const [a, b] = [parse(old), parse(now)];
  if (!a || !b) return false;
  return a.origin === b.origin || (a.protocol === "http:" && b.protocol === "https:" && !a.port && !b.port && a.hostname === b.hostname);
}

/** Whether others on the way can read what is sent. */
export const isUnencrypted = (url: string) => /^\s*http:/i.test(url);
