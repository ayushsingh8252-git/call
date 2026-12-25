export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly fields: Record<string, string> = {}) {
    super(message);
  }
}

let workspaceId: string | null = null;
export const setWorkspace = (id: string | null) => { workspaceId = id; };

export async function api<T = unknown>(path: string, options: { method?: string; body?: unknown; headers?: Record<string, string> } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: options.method ?? "GET",
      headers: {
        "X-Requested-With": "pickup",
        ...(options.body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(workspaceId ? { "X-Workspace-Id": workspaceId } : {}),
        ...options.headers,
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError("Could not reach the server. Check your connection and try again.", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const fallback = res.status >= 500 ? "The server is not responding. Try again in a moment." : "The request failed.";
    throw new ApiError(typeof data?.detail === "string" ? data.detail : fallback, res.status, data?.fields);
  }
  return data as T;
}
