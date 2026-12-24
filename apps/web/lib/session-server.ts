import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { webOrigin } from "./backend";

export function authConfigured() {
  const url = process.env.TWIGGY_SUPABASE_URL ?? process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
  const key = process.env.TWIGGY_SUPABASE_PUBLISHABLE_KEY ?? process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";
  const parsed = URL.parse(url);
  if (!parsed || parsed.origin !== url || parsed.username || parsed.password ||
      (process.env.VERCEL_ENV === "production" && parsed.protocol !== "https:") ||
      (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && parsed.hostname === "127.0.0.1")) ||
      !key || key.startsWith("sb_secret_")) return null;
  if (key.split(".").length === 3) {
    try {
      if (JSON.parse(Buffer.from(key.split(".")[1], "base64url").toString()).role !== "anon") return null;
    } catch { return null; }
  } else if (!key.startsWith("sb_publishable_")) return null;
  return { url, key };
}

export function appOrigin(request: Request) {
  return webOrigin(process.env.TWIGGY_WEB_ORIGIN, request.url, process.env.VERCEL_ENV === "production");
}

export function sameOrigin(request: Request) {
  const origin = appOrigin(request);
  return origin !== null && request.headers.get("origin") === origin;
}

export async function authClient(request: Request) {
  const config = authConfigured();
  const origin = appOrigin(request);
  if (!config || !origin) return null;
  const jar = await cookies();
  return createServerClient(config.url, config.key, {
    cookieOptions: { httpOnly: true, secure: origin.startsWith("https:"), sameSite: "lax", path: "/" },
    cookies: {
      getAll: () => jar.getAll(),
      setAll: (values) => values.forEach(({ name, value, options }) => jar.set(name, value, options)),
    },
  });
}

export const privateHeaders = { "Cache-Control": "private, no-store" };

export function failure(status: number, code: string, message: string) {
  return Response.json({ error: { code, message, details: {} } }, { status, headers: privateHeaders });
}
