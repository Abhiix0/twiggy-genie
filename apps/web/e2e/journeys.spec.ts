import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { addFirst, onboard, openRestaurant, screenshot, send } from "./support";

test("signup, profile, sign-out and login through the Supabase adapter", async ({ page }) => {
  const { email, password } = await onboard(page);
  await expect(page.getByText("Peanuts", { exact: false }).first()).toBeVisible();
  expect(await page.evaluate(() => document.cookie)).not.toContain("auth-token");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Profile" }).click();
  await page.getByLabel("Default order budget (₹)").fill("700");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Food preferences saved." })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(password);
  const login = page.waitForResponse((response) => response.url().endsWith("/api/session") && response.request().method() === "POST", { timeout: 10_000 });
  await page.getByRole("button", { name: "Sign in" }).click();
  expect((await login).status()).toBe(200);
  await expect(page.getByRole("heading", { name: "Explore by cuisine" })).toBeVisible();
  await expect(page.getByText("₹700 / order")).toBeVisible();
});

test("real discovery, menu, cart, checkout and cancellable order", async ({ page }) => {
  await onboard(page);
  await openRestaurant(page);
  await screenshot(page, "menu-1440");
  await addFirst(page);
  const cart = page.getByRole("region", { name: "Current cart" });
  await cart.getByRole("button", { name: /^Increase / }).click();
  await expect(cart.getByText("2 items")).toBeVisible();
  await cart.getByRole("button", { name: /^Decrease / }).click();
  await expect(cart.getByText("1 item")).toBeVisible();
  await cart.getByRole("link", { name: "Review order" }).click();
  await page.getByRole("button", { name: "Review order" }).click();
  const quote = page.getByRole("dialog", { name: "Review your order" });
  await expect(quote.getByText("Order total")).toBeVisible();
  await screenshot(page, "checkout-1440");
  await quote.getByRole("button", { name: /^Confirm order/ }).click();
  await expect(page).toHaveURL(/\/orders\/[a-f0-9-]+$/);
  await expect(page.getByRole("list", { name: "Order lifecycle" }).getByText("Order placed")).toBeVisible();
  await screenshot(page, "tracking-1440");
  await page.getByRole("button", { name: "Cancel order" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel order" }).click();
  await expect(page.getByRole("list", { name: "Order lifecycle" }).getByText("Order cancelled")).toBeVisible();
  await page.getByRole("button", { name: "Reorder", exact: true }).click();
  await page.getByRole("dialog", { name: "Reorder these dishes?" }).getByRole("button", { name: "Add these dishes" }).click();
  await expect(page).toHaveURL(/\/cart$/);
  await expect(page.getByRole("region", { name: "Current cart" }).getByText("1 item")).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
});

test("separate manual budget and high-value acknowledgments", async ({ page }) => {
  await onboard(page, { budget: 1 });
  await openRestaurant(page);
  await addFirst(page);
  const response = await page.request.get("/api/commerce/cart");
  const cart = await response.json();
  const line = cart.items[0];
  const quantity = Math.max(2, Math.floor(200000 / line.dish.price_paise) + 1);
  const changed = await page.evaluate(({ line, quantity, version }) => fetch("/api/commerce/cart/items/" + line, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ quantity, expected_version: version }),
  }).then((result) => result.status), { line: line.dish.dish_id, quantity, version: cart.version });
  expect(changed).toBe(200);
  await page.goto("/cart");
  await page.getByRole("button", { name: "Review order" }).click();
  await page.getByRole("button", { name: "Continue to budget approval" }).click();
  await page.getByRole("button", { name: "Approve budget overage", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Confirm high-value order" })).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  await page.getByRole("button", { name: "Confirm high-value order", exact: true }).click();
  await expect(page).toHaveURL(/\/orders\/[a-f0-9-]+$/);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
});

test("Genie streams real tools, edits the cart, approves once and restores history", async ({ page, browser }) => {
  await onboard(page);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Genie" }).click();
  await page.getByRole("button", { name: "New chat" }).click();
  await send(page, "Add a vegetarian dish under ₹900");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Current cart" }).getByText("1 item")).toBeVisible();
  await expect(page.getByText("Tool activity", { exact: false }).first()).toBeVisible();
  await screenshot(page, "genie-1440");
  await send(page, "Make it two");
  await expect(page.getByRole("region", { name: "Current cart" }).getByText("2 items")).toBeVisible();
  await send(page, "Checkout");
  const quote = page.getByRole("region", { name: "Genie checkout approval" });
  await expect(quote).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  await quote.getByRole("button", { name: "Approve this quote" }).click();
  await expect(page.getByRole("link", { name: "Track order" })).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
  const conversation = await page.getByLabel("Conversation history").inputValue();
  await page.reload();
  await expect(page.getByText("Add a vegetarian dish under ₹900", { exact: true })).toBeVisible();
  await send(page, "yes");
  await expect(page.getByRole("alert").filter({ hasText: /preview|approv/i })).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
  const other = await browser.newPage();
  try {
    await onboard(other);
    const response = await other.request.get("/api/commerce/genie/conversations/" + conversation);
    expect(response.status()).toBe(404);
    expect((await (await other.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  } finally { await other.context().close(); }
});

test("unavailable items, backend diet enforcement and network recovery", async ({ page }) => {
  await onboard(page);
  const restaurants = JSON.parse(await readFile("../../data/twiggy_genie_v1/restaurants.json", "utf8")) as { id: string; city: string; is_open: boolean }[];
  const dishes = JSON.parse(await readFile("../../data/twiggy_genie_v1/dishes.json", "utf8")) as { id: string; restaurant_id: string; veg_type: string }[];
  const closed = restaurants.find((item) => item.city === "Bengaluru" && !item.is_open)!;
  await page.goto("/restaurants/" + closed.id);
  await expect(page.getByText("Closed", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Add / }).first()).toBeDisabled();
  const open = new Set(restaurants.filter((item) => item.city === "Bengaluru" && item.is_open).map((item) => item.id));
  const blocked = dishes.find((item) => open.has(item.restaurant_id) && item.veg_type === "nonveg")!;
  const rejected = await page.evaluate((dish_id) => fetch("/api/commerce/cart/items", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dish_id }),
  }).then((response) => response.status), blocked.id);
  expect(rejected).toBe(409);
  expect((await (await page.request.get("/api/commerce/cart")).json()).items).toEqual([]);
  await page.route("**/api/commerce/restaurants?**", (route) => route.abort("failed"));
  await page.goto("/");
  await expect(page.getByRole("alert").filter({ hasText: "Connection interrupted" })).toBeVisible();
  await page.unroute("**/api/commerce/restaurants?**");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: /^View menu for/ }).first()).toBeVisible();
});

test("responsive navigation and accessible mobile cart sheet", async ({ page }) => {
  await onboard(page);
  for (const width of [360, 390, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: width < 500 ? 820 : 940 });
    await expect(page.getByRole("link", { name: /^View menu for/ }).first()).toBeVisible();
    await screenshot(page, "home-" + width);
  }
  await page.setViewportSize({ width: 390, height: 820 });
  await openRestaurant(page);
  await screenshot(page, "menu-390");
  await addFirst(page);
  await page.getByRole("button", { name: /View cart/, exact: false }).click();
  const sheet = page.getByRole("dialog", { name: "Cart", exact: true });
  await expect(sheet).toBeVisible();
  await expect(sheet.getByRole("region", { name: "Current cart" })).toBeVisible();
  await screenshot(page, "cart-sheet-390");
  await page.keyboard.press("Escape");
  await expect(sheet).not.toBeVisible();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Genie" }).click();
  await send(page, "Find a vegetarian dinner under ₹500");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await screenshot(page, "genie-390");
});

test("MCP connection settings, scoped token lifecycle and session-loss recovery", async ({ page }) => {
  await onboard(page);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Profile" }).click();
  await page.getByRole("link", { name: "Connect an MCP client" }).click();
  await expect(page.getByRole("heading", { name: "Connect to Twiggy MCP" })).toBeVisible();
  await expect(page.getByText("search_restaurants", { exact: true })).toBeVisible();
  await screenshot(page, "connect-1440");
  await page.getByRole("button", { name: "Issue token" }).click();
  await expect(page.getByLabel("Token ID", { exact: true })).toHaveValue(/^[0-9a-f-]{36}$/);
  await page.getByRole("button", { name: "Revoke token" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Integration token revoked." })).toBeVisible();
  await expect(page.getByLabel("Token ID", { exact: true })).toHaveCount(0);
  await page.context().clearCookies();
  await page.getByRole("button", { name: "Issue token" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  expect((await page.request.get("/api/commerce/cart")).status()).toBe(401);
});

test("an interrupted Genie stream restores conversation and cart state", async ({ page }) => {
  await onboard(page);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Genie" }).click();
  const response = page.waitForResponse((value) => value.url().endsWith("/messages") && value.request().method() === "POST");
  await send(page, "Stop this discovery after opening the stream.");
  expect((await response).headers()["content-type"]).toContain("text/event-stream");
  await page.getByRole("button", { name: "Stop generation" }).click();
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible();
  await expect(page.getByText("Stop this discovery after opening the stream.", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Current cart" }).getByText("0 items")).toBeVisible();
  await send(page, "Find a vegetarian dinner under ₹500");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible();
});
