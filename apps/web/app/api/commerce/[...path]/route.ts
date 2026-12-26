import { backendOrigin, waitForBackend } from "../../../../lib/backend";
import { authClient, failure, privateHeaders, sameOrigin } from "../../../../lib/session-server";

export const maxDuration = 150;

const id = "[a-zA-Z0-9-]{1,64}";
const routes: [RegExp, string[]][] = [
  [/^profile$/, ["GET", "PATCH"]],
  [/^readiness$/, ["GET"]],
  [/^meal-recommendations$/, ["GET"]],
  [new RegExp("^restaurants(?:/" + id + "/menu)?$"), ["GET"]],
  [/^cart$/, ["GET", "DELETE"]],
  [/^cart\/(?:items|replace|preview|confirm)$/, ["POST"]],
  [new RegExp("^cart/items/" + id + "$"), ["PATCH", "DELETE"]],
  [/^orders$/, ["GET", "POST"]],
  [new RegExp("^orders/" + id + "$"), ["GET"]],
  [new RegExp("^orders/" + id + "/events$"), ["GET"]],
  [new RegExp("^orders/" + id + "/cancel$"), ["POST"]],
  [/^mcp\/tokens$/, ["POST"]],
  [new RegExp("^mcp/tokens/" + id + "$"), ["DELETE"]],
  [/^genie\/conversations$/, ["GET", "POST"]],
  [new RegExp("^genie/conversations/" + id + "$"), ["GET"]],
  [new RegExp("^genie/conversations/" + id + "/(?:messages|approve|turns/" + id + "/cancel)$"), ["POST"]],
];

async function proxy(request: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const route = path.join("/");
  if (!routes.some(([pattern, methods]) => pattern.test(route) && methods.includes(request.method))) {
    return failure(404, "NOT_FOUND", "This action is unavailable.");
  }
  if (request.method !== "GET" && !sameOrigin(request)) {
    return failure(403, "ORIGIN_REJECTED", "Open Twiggy to perform this action.");
  }
  try {
    const auth = await authClient(request);
    const session = auth ? (await auth.auth.getSession()).data.session : null;
    if (!session) return failure(401, "UNAUTHENTICATED", "Sign in to continue.");
    const requestUrl = new URL(request.url);
    const origin = backendOrigin(process.env.TWIGGY_BACKEND_ORIGIN);
    if (process.env.VERCEL_ENV === "production" && !origin.startsWith("https:")) {
      return failure(503, "BACKEND_NOT_CONFIGURED", "Set the HTTPS commerce backend origin.");
    }
    if (route === "readiness") {
      return await waitForBackend(origin, request.signal)
        ? Response.json({ status: "ready" }, { headers: privateHeaders })
        : failure(503, "BACKEND_STARTUP_TIMEOUT", "The kitchen is taking longer than expected.");
    }
    const target = new URL("/api/" + route + requestUrl.search, origin);
    const body = request.method === "GET" || !request.body ? undefined : await request.text();
    if (body && body.length > 16_384) return failure(413, "INPUT_TOO_LARGE", "This request is too large.");
    const sse = /^genie\/conversations\/[^/]+\/(?:messages|approve)$/.test(route) ||
      /^orders\/[^/]+\/events$/.test(route);
    const upstream = await fetch(target, {
      method: request.method,
      headers: {
        Authorization: "Bearer " + session.access_token,
        Accept: sse ? "text/event-stream, application/json" : "application/json",
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(sse ? 150_000 : 12_000)]),
    });
    const contentType = upstream.headers.get("content-type");
    if (request.method === "GET" && upstream.ok && !contentType?.includes(sse ? "text/event-stream" : "application/json")) {
      await upstream.body?.cancel();
      return failure(503, "CONNECTION_INTERRUPTED", "The kitchen is temporarily unavailable. Try again.");
    }
    const turnId = upstream.headers.get("x-turn-id");
    const retryAfter = upstream.headers.get("retry-after");
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        ...privateHeaders,
        ...(contentType ? { "Content-Type": contentType } : {}),
        ...(sse ? { "X-Accel-Buffering": "no" } : {}),
        ...(turnId ? { "X-Turn-Id": turnId } : {}),
        ...(retryAfter ? { "Retry-After": retryAfter } : {}),
      },
    });
  } catch {
    return failure(503, "CONNECTION_INTERRUPTED", "Connection interrupted. Refresh your latest state before retrying.");
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
