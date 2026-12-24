import { appOrigin, authClient, failure, privateHeaders } from "../../../lib/session-server";

export async function GET(request: Request) {
  try {
    const client = await authClient(request);
    if (!client) return Response.json({ configured: false, signedIn: false }, { headers: privateHeaders });
    const { data } = await client.auth.getSession();
    return Response.json({ configured: true, signedIn: Boolean(data.session) }, { headers: privateHeaders });
  } catch {
    return failure(503, "AUTH_UNAVAILABLE", "The sign-in service is temporarily unavailable.");
  }
}

export async function POST(request: Request) {
  const origin = appOrigin(request);
  if (!origin || request.headers.get("origin") !== origin) return failure(403, "ORIGIN_REJECTED", "Open Twiggy to sign in.");
  try {
    const client = await authClient(request);
    if (!client) return failure(503, "AUTH_NOT_CONFIGURED", "Sign-in has not been configured for this installation.");
    const body: unknown = await request.json().catch(() => null);
    if (!body || typeof body !== "object" || !("action" in body)) {
      return failure(422, "INVALID_INPUT", "Choose a sign-in action.");
    }
    if (body.action === "logout") {
      const { error } = await client.auth.signOut({ scope: "local" });
      return error ? failure(503, "AUTH_UNAVAILABLE", "Sign-out could not be verified. Try again.") :
        Response.json({ signedIn: false }, { headers: privateHeaders });
    }
    if ((body.action !== "login" && body.action !== "signup") ||
        !("email" in body) || typeof body.email !== "string" || body.email.length > 254 ||
        !("password" in body) || typeof body.password !== "string" || body.password.length > 256) {
      return failure(422, "INVALID_INPUT", "Enter your email address and password.");
    }
    const options = { email: body.email.trim(), password: body.password };
    const result = body.action === "login" ? await client.auth.signInWithPassword(options) :
      await client.auth.signUp({ ...options, options: { emailRedirectTo: origin + "/auth/callback" } });
    if (result.error) {
      return failure(result.error.status === 429 ? 429 : 400, "AUTH_FAILED",
        result.error.status === 429 ? "Too many attempts. Try again shortly." :
          body.action === "login" ? "Sign-in failed. Check your credentials and email verification." :
            "Sign-up failed. Check the email and use a password that meets the provider requirements.");
    }
    return Response.json({ signedIn: Boolean(result.data.session) }, { headers: privateHeaders });
  } catch {
    return failure(503, "AUTH_UNAVAILABLE", "The sign-in service is temporarily unavailable.");
  }
}
