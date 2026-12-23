import assert from "node:assert/strict";
import test from "node:test";
import { backendIsHealthy, backendOrigin, mcpEndpoint } from "../lib/backend.ts";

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
