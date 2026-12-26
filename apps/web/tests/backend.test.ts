import assert from "node:assert/strict";
import test from "node:test";
import { backendIsHealthy, backendOrigin, mcpEndpoint, waitForBackend, webOrigin } from "../lib/backend.ts";

test("hosted auth uses an explicit HTTPS origin even when the incoming host differs", () => {
  const request = "https://other.example.org/auth/callback";
  assert.equal(webOrigin(undefined, request, true), null);
  assert.equal(webOrigin("http://127.0.0.1:3000", request, true), null);
  assert.equal(webOrigin("https://twiggy.example.org/settings", request, true), null);
  assert.equal(webOrigin("https://twiggy.example.org", request, true), "https://twiggy.example.org");
  assert.equal(webOrigin(undefined, "http://127.0.0.1:3000/auth/callback"), "http://127.0.0.1:3000");
});

test("uses loopback by default and accepts a clean HTTPS origin", () => {
  assert.equal(backendOrigin(), "http://127.0.0.1:8000");
  assert.equal(backendOrigin("https://backend.example.org"), "https://backend.example.org");
});

test("rejects credentials, paths, queries, and plaintext remote origins", () => {
  for (const origin of [
    "https://user:password@backend.example.org",
    "invalid origin",
    "https://backend.example.org/healthz",
    "https://backend.example.org?token=placeholder",
    "http://backend.example.org",
  ]) {
    assert.throws(() => backendOrigin(origin));
  }
});

test("reports health only for a successful expected response", async () => {
  const origin = "https://backend.example.org";
  assert.equal(await backendIsHealthy(origin, async (url, options) => {
    assert.equal(String(url), `${origin}/healthz`);
    assert.equal(options?.redirect, "error");
    return Response.json({ status: "ok" });
  }), true);
  assert.equal(await backendIsHealthy(origin, async () =>
    Response.json({ status: "ok" }, { status: 503 })), false);
  assert.equal(await backendIsHealthy(origin, async () => Response.json({ status: "unknown" })), false);
  assert.equal(await backendIsHealthy(origin, async () => new Response("invalid JSON")), false);
  assert.equal(await backendIsHealthy(origin, async () => {
    throw new Error("simulated unavailable");
  }), false);
});

test("only exposes the exact MCP path on a clean, supported origin", () => {
  assert.equal(mcpEndpoint(undefined), "http://127.0.0.1:8000/mcp");
  assert.equal(mcpEndpoint("https://backend.example.org/mcp"), "https://backend.example.org/mcp");
  for (const value of ["https://user:pass@example.org/mcp", "https://example.org/mcp/", "https://example.org/mcp?token=placeholder"]) {
    assert.throws(() => mcpEndpoint(value));
  }
});

test("readiness ignores a liveness reply and retries transient failures at the fixed origin", async () => {
  const origin = "https://backend.example.org";
  const responses = [Response.json({status:"ok"}), new Response(null, {status:503}), Response.json({status:"ready"})];
  assert.equal(await waitForBackend(origin, new AbortController().signal, async (url, options) => {
    assert.equal(String(url), `${origin}/api/ready`);
    assert.equal(options?.redirect, "error");
    return responses.shift()!;
  }), true);
  assert.equal(responses.length, 0);
});

test("readiness stops on timeout, cancellation and non-retryable HTTP errors", async () => {
  const origin = "https://backend.example.org";
  let calls = 0;
  const unavailable = async () => { calls++; return new Response(null, {status:503}); };
  assert.equal(await waitForBackend(origin, new AbortController().signal, unavailable, 20), false);
  assert.equal(await waitForBackend(origin, AbortSignal.abort(), unavailable), false);
  assert.equal(calls, 1);
  assert.equal(await waitForBackend(origin, new AbortController().signal, async () => {
    calls++; return new Response(null, {status:403});
  }), false);
  assert.equal(calls, 2);
});
