import { appOrigin, authClient } from "../../../lib/session-server";

export async function GET(request: Request) {
  const code = new URL(request.url).searchParams.get("code");
  const origin = appOrigin(request);
  try {
    const client = code ? await authClient(request) : null;
    if (client && code && !(await client.auth.exchangeCodeForSession(code)).error) {
      return Response.redirect(new URL("/onboarding", origin), 303);
    }
  } catch { /* Redirect with a fixed message rather than provider diagnostics. */ }
  return Response.redirect(new URL("/login?verification=failed", origin), 303);
}
