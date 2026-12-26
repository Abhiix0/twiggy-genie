const localOrigin = "http://127.0.0.1:8000";

export function webOrigin(configured: string | undefined, requestUrl: string, hosted = false) {
  const loopback = ["127.0.0.1", "localhost", "[::1]"];
  const url = URL.parse(configured ?? requestUrl);
  if (!url || url.username || url.password || (configured && configured !== url.origin)) return null;
  if (hosted) return configured && url.protocol === "https:" ? url.origin : null;
  if (!configured && !loopback.includes(url.hostname)) return null;
  return url.protocol === "https:" || (url.protocol === "http:" && loopback.includes(url.hostname)) ? url.origin : null;
}

export function backendOrigin(value = localOrigin): string {
  const url = URL.parse(value);
  if (!url || url.username || url.password || value !== url.origin ||
      (url.protocol !== "https:" && !(url.protocol === "http:" && url.hostname === "127.0.0.1"))) {
    throw new Error("TWIGGY_BACKEND_ORIGIN must be an HTTPS origin or a loopback HTTP origin.");
  }
  return url.origin;
}

export function mcpEndpoint(value: string | undefined, backend?: string): string {
  if (!value) return backendOrigin(backend) + "/mcp";
  const url = URL.parse(value);
  if (!url || value !== backendOrigin(url.origin) + "/mcp") {
    throw new Error("TWIGGY_PUBLIC_MCP_URL must be a clean MCP URL ending in /mcp.");
  }
  return value;
}

export async function backendIsHealthy(
  value = process.env.TWIGGY_BACKEND_ORIGIN,
  request = fetch,
): Promise<boolean> {
  const origin = backendOrigin(value);
  try {
    const response = await request(new URL("/healthz", origin), {
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(1500),
    });
    if (!response.ok) return false;
    const body: unknown = await response.json();
    return typeof body === "object" && body !== null && "status" in body && body.status === "ok";
  } catch {
    return false;
  }
}

export async function waitForBackend(origin: string, signal: AbortSignal, request = fetch, budgetMs = 72_000) {
  const url = new URL("/api/ready", backendOrigin(origin));
  const budget = AbortSignal.any([signal, AbortSignal.timeout(budgetMs)]);
  let delay = 400;
  while (!budget.aborted) {
    try {
      const response = await request(url, {
        cache: "no-store", redirect: "error",
        signal: AbortSignal.any([budget, AbortSignal.timeout(12_000)]),
      });
      if (response.ok && response.headers.get("content-type")?.includes("application/json")) {
        const body: unknown = await response.json();
        if (typeof body === "object" && body !== null && "status" in body && body.status === "ready") return true;
      } else if (!response.ok && ![408, 502, 503, 504].includes(response.status)) return false;
      if (!response.bodyUsed) await response.body?.cancel();
    } catch {
      // A spin-up can interrupt a probe before HTTP headers arrive.
    }
    await new Promise<void>((resolve) => {
      if (budget.aborted) { resolve(); return; }
      const done = () => { clearTimeout(timer); budget.removeEventListener("abort", done); resolve(); };
      const timer = setTimeout(done, delay);
      budget.addEventListener("abort", done, { once: true });
    });
    delay = Math.min(delay * 2, 4_000);
  }
  return false;
}
