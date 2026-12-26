/** Where to go after signing in. Only pages of this app: a link could contain anything. */
export function safeNext(next: string | undefined): string {
  if (!next?.startsWith("/")) return "/";
  const url = read(next);
  if (!url || url.pathname === "/sign-in" || url.pathname === "/setup") return "/";
  const page = url.pathname + url.search + url.hash;
  // Reading "/.//evil" gives "//evil", which is another site when it's read again.
  return read(page) ? page : "/";
}

/** Reads an address the way the browser will. Null if it leads to another site. */
function read(address: string): URL | null {
  const here = "http://here.invalid";
  const url = URL.parse(address, here);
  return url?.origin === here ? url : null;
}
