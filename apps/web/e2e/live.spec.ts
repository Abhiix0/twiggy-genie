import { expect, test } from "@playwright/test";
import { onboard, send } from "./support";

test("one live model discovery turn through the browser", async ({ page }) => {
  await onboard(page);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Genie" }).click();
  await send(page, "Find me vegetarian dinner under ₹500, no peanuts. Search the catalogue and show me a suggestion.");
  await expect(page.getByText("Tool activity", { exact: false }).first()).toBeVisible({ timeout: 65_000 });
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible({ timeout: 65_000 });
  const id = await page.getByLabel("Conversation history").inputValue();
  await expect.poll(async () => {
    const history = await page.request.get("/api/commerce/genie/conversations/" + id);
    return (await history.json()).turns?.at(-1)?.status;
  }, { timeout: 65_000 }).toBe("completed");
  const result = await (await page.request.get("/api/commerce/genie/conversations/" + id)).json();
  const metrics = result.turns.at(-1).metrics;
  expect(metrics.model).toBe("openai/gpt-oss-20b");
  expect(metrics.provider_requests).toBeLessThanOrEqual(3);
  expect(metrics.tool_calls).toBeGreaterThan(0);
  expect(result.turns.at(-1).tools).toEqual(expect.arrayContaining([
    expect.objectContaining({ name: "search_restaurants", outcome: "ok" }),
  ]));
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  console.log("Live browser metrics", JSON.stringify({
    provider_requests: metrics.provider_requests, tool_calls: metrics.tool_calls, duration_ms: metrics.duration_ms,
    first_event_ms: metrics.first_event_ms, prompt_tokens: metrics.prompt_tokens, completion_tokens: metrics.completion_tokens,
    estimated_uncached_usd: metrics.estimated_uncached_usd,
  }));
});
