export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

export function query(params: Record<string, string | number | boolean | undefined>) {
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") values.set(key, String(value));
  }
  return values.size ? "?" + values.toString() : "";
}

export type ApiOptions = { method?: string; body?: unknown; signal?: AbortSignal };

export async function request(path: string, options: ApiOptions = {}) {
  const response = await fetch(path, {
    method: options.method,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    headers: options.body === undefined ? undefined : { "Content-Type": "application/json" },
    signal: options.signal,
    cache: "no-store",
    credentials: "same-origin",
  }).catch((error: unknown) => {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "NETWORK_ERROR", "Connection interrupted. Refresh your latest state before trying again.");
  });
  if (response.ok) return response;
  const body = await response.json().catch(() => null);
  if (response.status === 401 && typeof window !== "undefined" && path.startsWith("/api/commerce/")) {
    window.dispatchEvent(new Event("twiggy-session-expired"));
  }
  throw new ApiError(response.status, typeof body?.error?.code === "string" ? body.error.code : "REQUEST_FAILED",
    typeof body?.error?.message === "string" ? body.error.message : "This request could not be completed. Try again.");
}

export async function api<T>(path: string, options?: ApiOptions): Promise<T> {
  const response = await request("/api/commerce/" + path, options);
  return response.status === 204 || !response.headers.get("content-type") ? undefined as T : response.json();
}

export async function sessionAction(action: string, values?: { email: string; password: string }, signal?: AbortSignal) {
  const response = await request("/api/session", { method: "POST", body: { action, ...values }, signal });
  return response.json() as Promise<{ signedIn: boolean }>;
}

export function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : "Something went wrong. Refresh the page or try again.";
}
