import { appOrigin, authClient, failure } from "../../../lib/session-server";

export async function GET(request: Request) {
  const code = new URL(request.url).searchParams.get("code");
  const origin = appOrigin(request);
  if (!origin) return failure(503, "AUTH_NOT_CONFIGURED", "Set the application's sign-in origin.");
  try {
    const client = code ? await authClient(request) : null;
    if (client && code && !(await client.auth.exchangeCodeForSession(code)).error) {
      return Response.redirect(new URL("/onboarding", origin), 303);
    }
  } catch { /* Redirect with a fixed message rather than provider diagnostics. */ }
  return Response.redirect(new URL("/login?verification=failed", origin), 303);
}
