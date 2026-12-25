import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, beforeEach, vi } from "vitest";
import { SessionProvider } from "@/lib/session";

export const nav = { params: {} as Record<string, string>, push: vi.fn(), replace: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => nav, useParams: () => nav.params, usePathname: () => "/workspace", useSearchParams: () => new URLSearchParams(),
}));

// jsdom has no modal dialogs and no scrolling.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; };
Element.prototype.scrollTo ??= () => {};

type Reply = unknown | ((init: RequestInit) => unknown);
export class HttpFailure { constructor(readonly status: number, readonly body: unknown) {} }
export const requests: { route: string; init: RequestInit }[] = [];
let routes: Record<string, Reply> = {};

const ME = { id: "u1", email: "asha@example.com", full_name: "Asha Mehta", workspaces: [{ id: "w1", name: "Mehta Homes", is_demo: false, role: "owner" }] };

/** Answers fetch by "METHOD /path", ignoring the query. An unknown route fails the test loudly. */
export const serve = (r: Record<string, Reply>) => { routes = { ...routes, ...r }; };

beforeEach(() => {
  requests.length = 0;
  routes = { "GET /me": ME, "GET /workspace": { id: "w1", name: "Mehta Homes", is_demo: false, settings: {}, members: [{ id: "u1", name: "Asha Mehta", email: "", role: "owner" }] } };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const route = `${init.method ?? "GET"} ${url.replace("/api", "").split("?")[0]}`;
    requests.push({ route, init });
    if (!(route in routes)) throw new Error(`No test route for ${route}`);
    const found = routes[route];
    const reply = typeof found === "function" ? found(init) : found;
    return reply instanceof HttpFailure ? Response.json(reply.body, { status: reply.status }) : Response.json(reply);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

export function mount(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><SessionProvider fallback={() => null}>{ui}</SessionProvider></QueryClientProvider>);
}
