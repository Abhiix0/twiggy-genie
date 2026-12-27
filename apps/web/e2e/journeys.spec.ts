import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import manifest from "../public/food/manifest.json" with { type: "json" };
import { addFirst, onboard, openRestaurant, screenshot, send, sendAndWaitForReply } from "./support";
import { cuisines, type Page as CataloguePage, type Restaurant } from "../lib/commerce";

test("catalogue filters intersect and survive refresh, pagination and menu navigation", async ({ page }) => {
  await onboard(page);
  const catalogue = (cuisine?: string) => page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.ok() && url.pathname === "/api/commerce/restaurants" &&
      (cuisine === undefined || url.searchParams.get("cuisine") === cuisine);
  });
  for (const cuisine of cuisines) {
    const pending = catalogue(cuisine);
    const button = page.getByRole("button", { name: cuisine, exact: true });
    await button.click();
    const results: CataloguePage<Restaurant> = await (await pending).json();
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("heading", { name: cuisine, exact: true })).toBeVisible();
    await expect(page.getByText(`${results.total_count} restaurants`, { exact: true })).toBeVisible();
    expect(results.items.every((item) => item.cuisine === cuisine)).toBe(true);
  }
  const all = catalogue();
  await page.getByRole("button", { name: "Show all cuisines" }).click();
  await all;
  const second = catalogue();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  expect(new URL((await second).url()).searchParams.get("offset")).toBe("8");
  await expect(page).toHaveURL(/[?&]offset=8(?:&|$)/);
  await expect(page.getByText("Page 2", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Page 2", { exact: true })).toBeVisible();
  const upcoming = catalogue("North Indian");
  await page.getByRole("button", { name: "North Indian", exact: true }).click();
  expect(new URL((await upcoming).url()).searchParams.get("offset")).toBe("0");
  await page.getByRole("button", { name: "Filters", exact: true }).click();
  await page.getByRole("combobox", { name: "Diet", exact: true }).selectOption("veg");
  await page.getByLabel("Maximum dish price (₹)").fill("500");
  await page.getByLabel("Minimum dish rating").fill("3");
  await page.getByLabel("Maximum ETA (min)").fill("90");
  await page.getByRole("combobox", { name: "Spice", exact: true }).selectOption("medium");
  const matched = catalogue("North Indian");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const combined = await matched;
  const data: CataloguePage<Restaurant> = await combined.json();
  expect(data.items.length).toBeGreaterThan(0);
  for (const item of data.items) for (const dish of item.matching_dishes) {
    expect(dish.veg_type).toBe("veg");
    expect(dish.allergens).not.toContain("peanut");
    expect(dish.price_paise).toBeLessThanOrEqual(50000);
    expect(dish.rating).toBeGreaterThanOrEqual(3);
    expect(dish.spice_level).toBeGreaterThanOrEqual(2);
    expect(dish.spice_level).toBeLessThanOrEqual(3);
  }
  const menu = page.waitForResponse((response) => response.ok() && new URL(response.url()).pathname.endsWith("/menu"));
  await page.getByRole("link", { name: /^View menu for/ }).first().click();
  const menuQuery = new URL((await menu).url()).searchParams;
  expect(menuQuery.get("max_price")).toBe("500");
  expect(menuQuery.get("min_dish_rating")).toBe("3");
  await page.goBack();
  await expect(page.getByRole("button", { name: "Clear Maximum price 500" })).toBeVisible();
  await screenshot(page, "p083-discovery-1440");
  await page.setViewportSize({ width: 390, height: 844 });
  await screenshot(page, "p083-discovery-390");
  await page.getByRole("button", { name: "Filters", exact: true }).click();
  await page.getByLabel("Maximum dish price (₹)").fill("1");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No matching restaurants" })).toBeVisible();
  await page.getByRole("button", { name: "Clear all filters" }).click();
  await expect(page.getByRole("heading", { name: "Nearby restaurants" })).toBeVisible();
});

test("rapid cuisine selection suppresses an older response and Pune biryani is empty", async ({ page }) => {
  await onboard(page, { city: "Pune" });
  await expect(page.getByRole("link", { name: /^View menu for/ }).first()).toBeVisible();
  let release: () => void = () => {};
  const delay = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/api\/commerce\/restaurants\?/, async (route) => {
    if (new URL(route.request().url()).searchParams.get("cuisine") === "Biryani") await delay;
    await route.continue().catch(() => {});
  });
  const pending = page.waitForRequest((request) => new URL(request.url()).searchParams.get("cuisine") === "Biryani");
  await page.getByRole("button", { name: "Biryani", exact: true }).click();
  await pending;
  await expect(page.getByRole("link", { name: /^View menu for/ })).toHaveCount(0);
  await page.getByRole("button", { name: "North Indian", exact: true }).click();
  release();
  await expect(page.getByRole("button", { name: "North Indian", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("link", { name: /^View menu for/ }).first()).toBeVisible();
  const empty = page.waitForResponse((response) => response.ok() && new URL(response.url()).searchParams.get("cuisine") === "Biryani");
  await page.getByRole("button", { name: "Biryani", exact: true }).click();
  expect((await (await empty).json()).total_count).toBe(0);
  await expect(page.getByRole("heading", { name: "No matching restaurants" })).toBeVisible();
});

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

test("valid signup survives a 50-second readiness delay without resubmitting credentials", async ({ page }) => {
  let submits = 0;
  let probes = 0;
  let profiles = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/session" && request.method() === "POST") submits += 1;
  });
  await page.route("**/api/commerce/profile", async (route) => {
    if (route.request().method() === "GET" && profiles++ === 0) {
      await route.fulfill({ status: 503, json: { error: { code: "CONNECTION_INTERRUPTED", message: "Backend starting" } } });
    } else await route.continue();
  });
  await page.route("**/api/commerce/readiness", async (route) => {
    probes += 1;
    await new Promise((resolve) => setTimeout(resolve, 50_000));
    await route.continue();
  });
  await page.goto("/signup");
  await page.getByLabel("Email address").fill(`cold-${crypto.randomUUID()}@example.invalid`);
  await page.getByLabel("Password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Create account" }).dblclick();
  await expect(page.getByText("Waking up the kitchen…", { exact: true })).toBeVisible();
  await screenshot(page, "p083-kitchen-waking");
  await expect(page.getByRole("heading", { name: "Set up your food plan" })).toBeVisible({ timeout: 65_000 });
  expect(submits).toBe(1);
  expect(probes).toBe(1);
  expect(profiles).toBe(2);
});

test("readiness failure preserves the signed-in cookie and Retry restores onboarding", async ({ page }) => {
  let profiles = 0;
  let probes = 0;
  await page.route("**/api/commerce/profile", async (route) => {
    if (route.request().method() === "GET" && profiles++ === 0) {
      await route.fulfill({ status: 503, json: { error: { code: "CONNECTION_INTERRUPTED" } } });
    } else await route.continue();
  });
  await page.route("**/api/commerce/readiness", async (route) => {
    probes += 1;
    await route.fulfill({ status: 503, json: { error: { code: "BACKEND_STARTUP_TIMEOUT", message: "The kitchen is taking longer than expected." } } });
  });
  await page.goto("/signup");
  await page.getByLabel("Email address").fill(`retry-${crypto.randomUUID()}@example.invalid`);
  await page.getByLabel("Password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("alert").filter({hasText: "The kitchen is taking longer than expected."})).toBeVisible();
  expect((await (await page.request.get("/api/session")).json()).signedIn).toBe(true);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Set up your food plan" })).toBeVisible();
  expect(probes).toBe(1);
});

test("invalid credentials do not wake the commerce backend or retry sign-in", async ({ page }) => {
  let submits = 0;
  let probes = 0;
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path === "/api/session" && request.method() === "POST") submits++;
    if (path === "/api/commerce/readiness") probes++;
  });
  await page.goto("/login");
  await page.getByLabel("Email address").fill(`missing-${crypto.randomUUID()}@example.invalid`);
  await page.getByLabel("Password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert").filter({hasText: "Sign-in failed"})).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeEnabled();
  expect(submits).toBe(1);
  expect(probes).toBe(0);
});

test("real discovery, menu, cart, checkout and cancellable order", async ({ page }) => {
  await onboard(page);
  await openRestaurant(page);
  await screenshot(page, "menu-1440");
  const menuImage = page.getByRole("article").first().locator("[data-artwork]");
  await expect(menuImage.locator("img")).toBeVisible();
  await expect.poll(() => menuImage.locator("img").evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  await addFirst(page);
  const cart = page.getByRole("region", { name: "Current cart" });
  const cartState = await (await page.request.get("/api/commerce/cart")).json();
  const chosen = cartState.items[0].dish.dish_id as keyof typeof manifest.dish_images;
  await expect(menuImage).toHaveAttribute("data-artwork", manifest.dish_images[chosen]);
  await expect(cart.locator("[data-artwork]")).toHaveAttribute("data-artwork", manifest.dish_images[chosen]);
  await expect(page.locator(".restaurant-hero > [data-artwork]")).toHaveAttribute("data-artwork", /^\/food\/cuisines\//);
  await expect(page.locator(".restaurant-hero .restaurant-badge")).toHaveAttribute("data-artwork", /^\/food\/restaurant-badges\//);
  await cart.getByRole("button", { name: /^Increase / }).click();
  await expect(cart.getByText("2 items")).toBeVisible();
  await cart.getByRole("button", { name: /^Decrease / }).click();
  await expect(cart.getByText("1 item")).toBeVisible();
  await cart.getByRole("link", { name: "Review order" }).click();
  const previewResponse = page.waitForResponse((response) => response.url().endsWith("/cart/preview") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Review order" }).click();
  const { confirmation_id } = await (await previewResponse).json();
  const quote = page.getByRole("dialog", { name: "Review your order" });
  await expect(quote.getByText("Order total")).toBeVisible();
  await screenshot(page, "checkout-1440");
  await quote.getByRole("button", { name: /^Confirm order/ }).click();
  await expect(page).toHaveURL(/\/orders\/[a-f0-9-]+$/);
  await expect(page.getByRole("list", { name: "Order lifecycle" }).getByText("Order placed")).toBeVisible();
  const replay = await page.evaluate(async (confirmation_id) => {
    const response = await fetch("/api/commerce/orders", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmation_id }) });
    return { status: response.status, code: (await response.json()).error?.code };
  }, confirmation_id);
  expect(replay).toEqual({ status: 409, code: "CONFIRMATION_USED" });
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

test("Profile shows owned recent orders and reorders only into the cart", async ({ page, browser }) => {
  await onboard(page);
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "No orders yet" })).toBeVisible();
  await page.goto("/");
  await openRestaurant(page);
  await addFirst(page);
  await page.goto("/cart");
  await page.getByRole("button", { name: "Review order" }).click();
  await page.getByRole("dialog", { name: "Review your order" }).getByRole("button", { name: /^Confirm order/ }).click();
  await expect(page).toHaveURL(/\/orders\/[a-f0-9-]+$/);
  const id = new URL(page.url()).pathname.split("/").at(-1);
  await page.goto("/profile");
  const recent = page.getByRole("region", { name: "Recent orders" });
  await expect(recent.getByRole("link", { name: "View order" })).toHaveAttribute("href", `/orders/${id}`);
  await screenshot(page, "p083-profile-1440");
  await page.setViewportSize({ width: 390, height: 844 });
  await screenshot(page, "p083-profile-390");
  await recent.getByRole("button", { name: "Reorder" }).click();
  await page.getByRole("dialog", { name: "Reorder these dishes?" }).getByRole("button", { name: "Add these dishes" }).click();
  await expect(page).toHaveURL(/\/cart$/);
  expect((await (await page.request.get("/api/commerce/cart")).json()).items).toHaveLength(1);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
  const other = await browser.newPage({ viewport: {width:390, height:844} });
  try {
    await onboard(other);
    await other.goto("/profile");
    await expect(other.getByRole("heading", { name: "No orders yet" })).toBeVisible();
    expect((await other.request.get(`/api/commerce/orders/${id}`)).status()).toBe(404);
  } finally { await other.context().close(); }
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
  const quote = page.getByRole("dialog", { name: "Review your order" });
  await expect(quote.getByText(/Above your default budget/)).toBeVisible();
  await expect(quote.getByText("Diet and listed allergen checks passed.")).toBeVisible();
  await page.getByRole("button", { name: "Continue to budget approval" }).click();
  await page.getByRole("button", { name: "Approve budget overage", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Confirm high-value order" })).toBeVisible();
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  await page.getByRole("button", { name: "Confirm high-value order", exact: true }).click();
  await expect(page).toHaveURL(/\/orders\/[a-f0-9-]+$/);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(1);
});

test("a restored Genie ordinal selects the exact displayed catalogue item", async ({ page }) => {
  await onboard(page, { city: "Hyderabad" });
  await page.goto("/genie");
  await sendAndWaitForReply(page, "Show me biryani restaurants under ₹900");
  const cards = page.locator(".recommendation-list > li");
  await expect(cards.nth(1)).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Response complete" })).toBeVisible();
  const second = await cards.nth(1).getAttribute("data-dish-id");
  expect(second).toMatch(/^D\d{4}$/);
  await page.reload();
  await expect(cards.nth(1)).toHaveAttribute("data-dish-id", second!);
  await sendAndWaitForReply(page, "Add the second one");
  await expect(page.getByText("I added the selected recommendation to your cart.")).toBeVisible();
  const basket = await (await page.request.get("/api/commerce/cart")).json();
  expect(basket.items.map((line: { dish: { dish_id: string } }) => line.dish.dish_id)).toEqual([second]);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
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
  for (const width of [360, 390, 768, 1280, 1440, 1920]) {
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
  await sendAndWaitForReply(page, "Find a vegetarian dinner under ₹500");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await screenshot(page, "genie-390");
  await expect(page.getByRole("button", { name: /Open cart ·/ })).toBeHidden();
  await page.getByRole("button", { name: /^Open cart,/ }).click();
  await expect(sheet).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(sheet).toBeHidden();
  const composer = page.getByRole("textbox", { name: "Message Genie" });
  await composer.focus();
  await page.setViewportSize({ width: 390, height: 530 });
  await composer.scrollIntoViewIfNeeded();
  await expect(composer).toBeFocused();
  await expect(composer).toBeInViewport();
});

test("reduced motion keeps catalogue actions and Genie composer accessible", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 360, height: 780 });
  await onboard(page);
  const card = page.locator(".restaurant-card").first();
  await expect(card).toBeVisible();
  expect(await card.evaluate((element) => Number.parseFloat(getComputedStyle(element).animationDuration))).toBeLessThan(0.01);
  await page.goto("/genie");
  const composer = page.getByRole("textbox", { name: "Message Genie" });
  await composer.focus();
  await expect(composer).toBeVisible();
  await screenshot(page, "p083-genie-360-reduced-motion");
});

test("Genie transport failure restores the composer without replaying a message", async ({ page }) => {
  await onboard(page);
  await page.goto("/genie");
  let blocked = 0;
  const endpoint = /\/api\/commerce\/genie\/conversations\/[^/]+\/messages$/;
  await page.route(endpoint, (route) => { blocked += 1; return route.abort("failed"); }, { times: 1 });
  await send(page, "Order a vegetarian lunch");
  await expect(page.getByRole("alert").filter({ hasText: "Connection interrupted" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop generation" })).toHaveCount(0);
  await page.getByRole("button", { name: "Refresh conversation and cart" }).click();
  await sendAndWaitForReply(page, "Show my cart");
  await expect(page.getByText("Here is the current cart.", { exact: true })).toBeVisible();
  await expect(page.getByText("Order a vegetarian lunch", { exact: true })).toHaveCount(0);
  expect(blocked).toBe(1);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
  expect((await (await page.request.get("/api/commerce/cart")).json()).items).toEqual([]);
});

test("opt-in location saves an address on mobile and restores it after reload", async ({ page, context }) => {
  await page.setViewportSize({ width: 360, height: 820 });
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 12.975, longitude: 77.598, accuracy: 30 });
  await onboard(page, { beforeSave: async () => {
    await expect(page.getByText("Approximate ETA uses the selected city centre.")).toBeVisible();
    await expect(page.getByLabel(/latitude|longitude/i)).toHaveCount(0);
    await page.getByRole("button", { name: "Use my current location" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Location found." })).toBeVisible();
    await page.getByLabel("Delivery address").fill("2 Fixture Road, Apt 4");
  } });
  await page.goto("/profile#delivery-location");
  await expect(page.getByLabel("Delivery address")).toHaveValue("2 Fixture Road, Apt 4");
  await expect(page.getByText(/ETA uses your saved location/)).toBeVisible();
  expect((await (await page.request.get("/api/commerce/profile")).json()).coordinate_source).toBe("user_supplied");
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(nav.getByRole("link", { name: "Home" })).toBeInViewport();
  await expect(nav.getByRole("link", { name: "Profile" })).toBeInViewport();
});

test("denied, timed-out and coarse location fixes preserve manual address entry", async ({ page }) => {
  const mockLocation = (code: number) => page.evaluate((code) => {
    Object.defineProperty(navigator.geolocation, "getCurrentPosition", { configurable: true, value: (
      success: PositionCallback, fail: PositionErrorCallback,
    ) => code ? fail({ code } as GeolocationPositionError) : success({
      coords: { latitude: 12.97, longitude: 77.59, accuracy: 1600 },
    } as GeolocationPosition) });
  }, code);
  await onboard(page, { beforeSave: async () => {
    const address = page.getByLabel("Delivery address");
    await address.fill("14 Manual Fixture Street");
    for (const [code, message] of [[1, "permission was denied"], [3, "request timed out"], [0, "too imprecise"]] as const) {
      await mockLocation(code);
      await page.getByRole("button", { name: "Use my current location" }).click();
      await expect(page.getByRole("status").filter({ hasText: message })).toBeVisible();
      await expect(address).toHaveValue("14 Manual Fixture Street");
    }
    await page.getByRole("button", { name: "Use approximate city centre" }).click();
  } });
  const profile = (await (await page.request.get("/api/commerce/profile")).json());
  expect(profile.address_text).toBe("14 Manual Fixture Street");
  expect(profile.coordinate_source).toBe("demo_city_center");
});

test("checkout address changes invalidate quotes and keep incompatible cart changes explicit", async ({ page, context }) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 28.6139, longitude: 77.209, accuracy: 25 });
  await onboard(page);
  await openRestaurant(page);
  await addFirst(page);
  await page.goto("/cart");
  const previewResponse = page.waitForResponse((response) => response.url().endsWith("/cart/preview") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Review order" }).click();
  const { confirmation_id } = await (await previewResponse).json();
  await page.getByRole("button", { name: "Back to cart" }).click();
  await page.getByRole("link", { name: "Edit delivery details" }).click();
  await expect(page).toHaveURL(/\/profile#delivery-location$/);
  await page.getByLabel("Delivery address").fill("21 Updated Fixture Lane");
  await page.getByRole("button", { name: "Use my current location" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Location found." })).toBeVisible();
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "outside the selected city's delivery area" })).toBeVisible();
  await page.getByLabel("Delivery city").selectOption("Delhi");
  const conflict = page.waitForResponse((response) =>
    response.request().method() === "PATCH" && new URL(response.url()).pathname === "/api/commerce/profile",
  );
  await page.getByRole("button", { name: "Save preferences" }).click();
  expect((await conflict).status()).toBe(409);
  await expect(page.getByRole("link", { name: "Review and edit the items in your cart" })).toBeVisible();
  expect((await (await page.request.get("/api/commerce/cart")).json()).items).toHaveLength(1);
  await page.getByLabel("Delivery city").selectOption("Bengaluru");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Food preferences saved." })).toBeVisible();
  const rejected = await page.evaluate(async (confirmation_id) => {
    const response = await fetch("/api/commerce/cart/confirm", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmation_id, approve: true }) });
    return { status: response.status, code: (await response.json()).error?.code };
  }, confirmation_id);
  expect(rejected).toEqual({ status: 409, code: "CONFIRMATION_STALE" });
  await page.goto("/cart");
  await expect(page.getByText("21 Updated Fixture Lane", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Remove / }).click();
  await expect(page.getByText("Your cart is empty.")).toBeVisible();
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
  await sendAndWaitForReply(page, "Find a vegetarian dinner under ₹500");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible();
});
