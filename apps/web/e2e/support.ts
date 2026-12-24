import { expect, type Page } from "@playwright/test";

export async function onboard(page: Page, options: { budget?: number; city?: string; beforeSave?: (page: Page) => Promise<void> } = {}) {
  const email = "browser-" + crypto.randomUUID() + "@example.invalid";
  const password = crypto.randomUUID();
  await page.goto("/signup");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Set up your food plan" })).toBeVisible();
  await page.getByLabel("Delivery city").selectOption(options.city ?? "Bengaluru");
  await page.getByLabel("Diet", { exact: true }).selectOption("veg");
  await page.getByRole("checkbox", { name: "Peanuts" }).check();
  await page.getByLabel("Default order budget (₹)").fill(String(options.budget ?? 1800));
  await options.beforeSave?.(page);
  await page.getByRole("button", { name: "Save and explore" }).click();
  await expect(page.getByRole("heading", { name: "Explore by cuisine" })).toBeVisible();
  return { email, password };
}

export async function openRestaurant(page: Page) {
  await page.getByRole("button", { name: "North Indian", exact: true }).click();
  await expect(page.getByRole("heading", { name: "North Indian", exact: true })).toBeVisible();
  const menu = page.getByRole("article").filter({ hasText: "North Indian" }).getByRole("link", { name: /^View menu for/ }).first();
  await expect(menu).toBeVisible();
  await menu.click();
  await expect(page.getByRole("heading", { name: "Menu", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Add / }).first()).toBeEnabled();
}

export async function addFirst(page: Page) {
  await page.getByRole("button", { name: /^Add / }).first().click();
  await expect(page.getByRole("status").filter({ hasText: "to your cart" })).toBeVisible();
}

export async function send(page: Page, text: string) {
  await page.getByRole("textbox", { name: "Message Genie" }).fill(text);
  await page.getByRole("button", { name: "Send message" }).click();
}

export async function screenshot(page: Page, name: string) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const dismiss = page.getByRole("button", { name: "Dismiss notification" });
  if (await dismiss.isVisible() && !(await page.getByRole("dialog").count())) await dismiss.click();
  const folder = process.env.TWIGGY_BROWSER_SCREENSHOTS ?? "../../.local/p05-screens";
  await page.screenshot({ path: folder + "/" + name + ".png", animations: "disabled" });
}
