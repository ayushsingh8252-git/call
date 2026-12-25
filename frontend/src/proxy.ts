import { NextResponse, type NextRequest } from "next/server";

/** Sends /api to the backend, so the browser sees one origin, and gives every page a strict CSP. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/")) {
    return NextResponse.rewrite(new URL(pathname + search, process.env.API_ORIGIN ?? "http://127.0.0.1:8000"));
  }
  const dev = process.env.NODE_ENV === "development";
  const nonce = btoa(crypto.randomUUID());
  // The live event socket connects to the backend directly.
  const backend = new URL(process.env.PUBLIC_BACKEND_URL ?? "http://localhost:8000");
  const socket = `${backend.protocol === "https:" ? "wss" : "ws"}://${backend.host}`;
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "media-src 'self'",
    `connect-src 'self' ${socket}${dev ? " ws://localhost:*" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("Referrer-Policy", "same-origin");
  return response;
}

export const config = { matcher: ["/((?!_next/static|_next/image|icon.svg).*)"] };
