import { NextResponse, type NextRequest } from "next/server";

import { NARROW_MENU, NARROW_MENU_SECONDS } from "@/lib/narrow-menu";

const DEVELOPMENT = process.env.NODE_ENV === "development";

/** Runs before every page. */
export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.getRandomValues(new Uint8Array(16))).toString("base64");
  const policy = contentSecurityPolicy(nonce);

  const headers = new Headers(request.headers);
  // Layouts don't know which page was asked for, and sign-in has to lead back to it.
  headers.set("x-page", request.nextUrl.pathname + request.nextUrl.search);
  // Next.js reads the nonce from the policy and puts it on its own scripts.
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);

  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  // Only with whole pages. A refresh could answer after the user has expanded the menu, and collapse it again.
  if (request.cookies.has(NARROW_MENU) && request.headers.get("accept")?.includes("text/html")) {
    response.cookies.set(NARROW_MENU, "1", { path: "/", maxAge: NARROW_MENU_SECONDS, sameSite: "lax" });
  }
  return response;
}

/** The app shows text from other websites. This makes sure that none of it can ever run as a script. */
function contentSecurityPolicy(nonce: string): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${DEVELOPMENT ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${DEVELOPMENT ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    "img-src 'self' blob: data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    // No upgrade-insecure-requests: the app has to work over plain http at home.
  ].join("; ");
}

export const config = {
  // Every page, but not the files.
  matcher: "/((?!_next/|api/|icons/|sw\\.js$|offline\\.html$|manifest\\.webmanifest$).*)",
};
