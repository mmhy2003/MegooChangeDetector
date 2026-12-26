/** Where to go after signing in. Only pages of this app: a link could contain anything. */
export function safeNext(next: string | undefined): string {
  if (!next?.startsWith("/")) return "/";
  const here = "http://here.invalid";
  let url: URL;
  try {
    url = new URL(next, here); // reads it the way the browser will, so tricks like "/\evil" show
  } catch {
    return "/";
  }
  if (url.origin !== here || url.pathname === "/sign-in" || url.pathname === "/setup") return "/";
  return url.pathname + url.search + url.hash;
}
