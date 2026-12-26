import { NextResponse, type NextRequest } from "next/server";

/** Tells layouts which page was asked for. Next.js doesn't, and sign-in has to lead back to it. */
export function proxy(request: NextRequest) {
  const headers = new Headers(request.headers);
  headers.set("x-page", request.nextUrl.pathname + request.nextUrl.search);
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: "/((?!_next/|api/|.*\\.).*)" };
