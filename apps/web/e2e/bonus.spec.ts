import { expect, test, type Page } from "@playwright/test";
import { addFirst, onboard, openRestaurant, screenshot, sendAndWaitForReply } from "./support";

type SpeechFixture = {
  starts: number;
  aborts: number;
  spoken: string[];
  stops: number;
  result: (text: string, final: boolean) => void;
  error: (code: string) => void;
  end: () => void;
};

declare global {
  interface Window { speechFixture: SpeechFixture }
}

async function installSpeech(page: Page, supported = true) {
  await page.addInitScript((available) => {
    const active: { recorder?: FakeRecognition } = {};
    const speech: SpeechFixture = {
      starts: 0, aborts: 0, stops: 0, spoken: [],
      result: (text, isFinal) => active.recorder?.onresult?.({ results: [{ isFinal, 0: { transcript: text } }] }),
      error: (error) => active.recorder?.onerror?.({ error }),
      end: () => active.recorder?.onend?.(),
    };
    class FakeRecognition {
      onresult?: (event: { results: { isFinal: boolean; 0: { transcript: string } }[] }) => void;
      onerror?: (event: { error: string }) => void;
      onend?: () => void;
      start() { active.recorder = this; speech.starts += 1; }
      stop() { this.onend?.(); }
      abort() { speech.aborts += 1; }
    }
    Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: undefined });
    Object.defineProperty(window, "webkitSpeechRecognition", { configurable: true, value: available ? FakeRecognition : undefined });
    Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
      getVoices: () => [],
      speak: (utterance: SpeechSynthesisUtterance) => { speech.spoken.push(utterance.text); },
      cancel: () => { speech.stops += 1; },
    } });
    window.speechFixture = speech;
  }, supported);
}

test("mic errors and unsupported speech leave typed Genie usable", async ({ page, browser }) => {
  await installSpeech(page);
  await onboard(page);
  await page.goto("/genie");
  for (const [code, message] of [
    ["no-speech", "No speech was detected"],
    ["not-allowed", "Microphone permission was denied"],
    ["network", "Speech recognition lost its connection"],
  ]) {
    await page.getByRole("button", { name: "Start microphone" }).click();
    await page.evaluate((error) => window.speechFixture.error(error), code);
    await expect(page.getByRole("status").filter({ hasText: message })).toBeVisible();
  }
  await sendAndWaitForReply(page, "Show my cart");
  await expect(page.getByText("Here is the current cart.", { exact: true })).toBeVisible();
  const unsupported = await browser.newPage({ storageState: await page.context().storageState() });
  try {
    await installSpeech(unsupported, false);
    await unsupported.goto("/genie");
    await unsupported.getByRole("button", { name: "Start microphone" }).click();
    await expect(unsupported.getByRole("status").filter({ hasText: "Microphone transcription is unavailable" })).toBeVisible();
    await expect(unsupported.getByRole("textbox", { name: "Message Genie" })).toBeEditable();
  } finally { await unsupported.context().close(); }
});

test("mobile speech is editable, explicitly sent and cancels stale callbacks", async ({ page }) => {
  await installSpeech(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await onboard(page, { city: "Hyderabad" });
  const picks = page.getByRole("region", { name: /picks|snack ideas|late-night options/i }).first();
  await expect(picks).toBeVisible();
  await picks.scrollIntoViewIfNeeded();
  await expect.poll(() => picks.getByRole("img").first().evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  await screenshot(page, "p085-meal-picks-390");
  await page.goto("/genie");
  await page.getByLabel("Mic language").selectOption("hi-IN");
  const composer = page.getByRole("textbox", { name: "Message Genie" });
  const mic = page.getByRole("button", { name: "Start microphone" });
  const speaker = page.getByRole("button", { name: "Spoken replies" });
  await expect(speaker).toHaveAttribute("aria-pressed", "false");
  await speaker.click();
  let submitted = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/messages")) submitted += 1;
  });
  await mic.click();
  await page.evaluate(() => window.speechFixture.result("Bhai ₹900 ke andar", false));
  await expect(page.getByRole("status").filter({ hasText: "Bhai ₹900 ke andar" })).toBeVisible();
  await expect(composer).toHaveValue("");
  await expect(page.getByRole("button", { name: "Send message" })).toBeDisabled();
  await screenshot(page, "p085-listening-390");
  await page.evaluate(() => window.speechFixture.result("Bhai ₹900 ke andar veg dikhao", true));
  await page.getByRole("button", { name: "Stop listening" }).click();
  await expect(composer).toHaveValue("Bhai ₹900 ke andar veg dikhao");
  expect(submitted).toBe(0);
  await sendAndWaitForReply(page, "Bhai ₹850 ke andar veg dikhao");
  await expect(page.getByRole("heading", { name: "From the catalogue" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop speaking" })).toBeVisible();
  expect(submitted).toBe(1);
  expect(await page.evaluate(() => window.speechFixture.spoken.length)).toBe(1);
  await mic.click();
  await expect(page.getByRole("button", { name: "Stop speaking" })).toHaveCount(0);
  expect(await page.evaluate(() => window.speechFixture.stops)).toBe(1);
  await page.getByRole("button", { name: "Cancel recording" }).click();
  await page.evaluate(() => {
    window.speechFixture.result("Stale transcription", true);
    window.speechFixture.end();
  });
  await expect(composer).toHaveValue("");
  expect(await page.evaluate(() => [window.speechFixture.starts, window.speechFixture.aborts])).toEqual([2, 1]);
});

test("voice cannot approve checkout and the owned inline tracking card restores after refresh", async ({ page }) => {
  await installSpeech(page);
  await onboard(page);
  await openRestaurant(page);
  await addFirst(page);
  await page.goto("/genie");
  await sendAndWaitForReply(page, "Checkout");
  const quote = page.getByRole("region", { name: "Genie checkout approval" });
  await expect(quote).toBeVisible();
  const orders = async () => (await (await page.request.get("/api/commerce/orders")).json()).total_count;
  await page.getByRole("button", { name: "Start microphone" }).click();
  await page.evaluate(() => {
    window.speechFixture.result("Haan, order kar do", true);
    window.speechFixture.end();
  });
  await expect(page.getByRole("textbox", { name: "Message Genie" })).toHaveValue("Haan, order kar do");
  expect(await orders()).toBe(0);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText(/visible approval button/i)).toBeVisible();
  expect(await orders()).toBe(0);
  const live = page.waitForResponse((response) => /\/orders\/[^/]+\/events$/.test(new URL(response.url()).pathname) && response.ok());
  await quote.getByRole("button", { name: "Approve this quote" }).click();
  await expect(live.then((response) => response.headers()["content-type"])).resolves.toContain("text/event-stream");
  const tracking = page.getByRole("region", { name: "Live order tracking" });
  await expect(tracking.getByRole("link", { name: "Track order" })).toBeVisible();
  expect(await orders()).toBe(1);
  await screenshot(page, "p085-inline-tracking-1440");
  await page.reload();
  await expect(tracking.getByRole("link", { name: "Track order" })).toBeVisible();
  await page.setViewportSize({ width: 360, height: 800 });
  await tracking.scrollIntoViewIfNeeded();
  await screenshot(page, "p085-inline-tracking-360");
  await tracking.getByRole("button", { name: "Cancel order" }).click();
  await tracking.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(tracking.getByRole("status")).toContainText("Cancelled");
  expect(await orders()).toBe(1);
});

test("Hyderabad demo doubles an affordable visible choice and needs a visible cancel approval", async ({ page }) => {
  await installSpeech(page);
  await onboard(page, {
    city: "Hyderabad", budget: 900,
    beforeSave: async () => { await page.getByRole("checkbox", { name: "Peanuts" }).uncheck(); },
  });
  await page.goto("/genie");
  await page.getByRole("button", { name: "Start microphone" }).click();
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("button", { name: "Start microphone" })).toBeEnabled();
  await page.evaluate(() => {
    window.speechFixture.result("Stale transcript from the previous chat", true);
    window.speechFixture.end();
  });
  await expect(page.getByRole("textbox", { name: "Message Genie" })).toHaveValue("");
  await sendAndWaitForReply(page, "Bhai ₹900 ke andar veg dikhao");
  const cards = page.locator("li[data-dish-id]");
  await expect(cards.first()).toBeVisible();
  const choices = await cards.evaluateAll((items) => items.map((item) => ({
    id: item.getAttribute("data-dish-id"),
    price: Number(item.querySelector(".card-action strong")?.textContent?.replace(/[^0-9.]/g, "")),
  })));
  const index = choices.findIndex(({ price }) => price > 300 && price <= 450);
  expect(index).toBeGreaterThanOrEqual(0);
  const ordinal = ["first", "second", "third", "fourth", "fifth", "sixth"][index];
  const selected = choices[index];
  const cart = async () => (await page.request.get("/api/commerce/cart")).json();
  const orders = async () => (await page.request.get("/api/commerce/orders")).json();
  await sendAndWaitForReply(page, "Add the " + ordinal + " one");
  await expect.poll(async () => (await cart()).items[0]?.dish.dish_id).toBe(selected.id);
  await sendAndWaitForReply(page, "Pehle wale ki quantity do kar do");
  await expect.poll(async () => (await cart()).items[0]?.quantity).toBe(2);
  const doubled = await cart();
  expect(doubled.total_paise).toBe(2 * selected.price * 100);
  await sendAndWaitForReply(page, "Pehle wale ki quantity teen kar do");
  await expect(page.getByRole("alert").filter({ hasText: /budget/i })).toBeVisible();
  const rejected = await cart();
  expect(rejected.version).toBe(doubled.version);
  expect(rejected.items).toEqual(doubled.items);
  expect((await orders()).total_count).toBe(0);

  await sendAndWaitForReply(page, "Checkout");
  const quote = page.getByRole("region", { name: "Genie checkout approval" });
  await quote.getByRole("button", { name: "Approve this quote" }).click();
  const tracking = page.getByRole("region", { name: "Live order tracking" });
  await expect(tracking.getByRole("link", { name: "Track order" })).toBeVisible();
  expect((await orders()).total_count).toBe(1);
  await page.getByRole("button", { name: "Start microphone" }).click();
  await page.evaluate(() => {
    window.speechFixture.result("Order cancel kar do", true);
    window.speechFixture.end();
  });
  await expect(page.getByRole("textbox", { name: "Message Genie" })).toHaveValue("Order cancel kar do");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText(/use Cancel order/i)).toBeVisible();
  expect((await orders()).items[0].status).not.toBe("CANCELLED");
  await tracking.getByRole("button", { name: "Cancel order" }).click();
  await tracking.getByRole("button", { name: "Keep order" }).click();
  expect((await orders()).items[0].status).not.toBe("CANCELLED");
  await tracking.getByRole("button", { name: "Cancel order" }).click();
  await tracking.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(tracking.getByRole("status")).toContainText("Cancelled");
  expect((await orders()).items[0].status).toBe("CANCELLED");
});

for (const width of [390, 1440]) {
  test(`Genie clears stale choices and requires fresh consent at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 940 });
    await onboard(page, {
      city: "Hyderabad", budget: 1000,
      beforeSave: async () => { await page.getByRole("checkbox", { name: "Peanuts" }).uncheck(); },
    });
    await page.goto("/genie");
    const cards = page.locator("li[data-dish-id]");
    const cart = async () => (await page.request.get("/api/commerce/cart")).json();
    const orders = async () => (await page.request.get("/api/commerce/orders")).json();
    const quote = page.getByRole("region", { name: "Genie checkout approval" });
    const search = "Show me biryani restaurants";
    await sendAndWaitForReply(page, search);
    await expect(cards.nth(2)).toBeVisible();
    const stale = await page.context().newPage();
    await stale.goto("/genie");
    const staleAdd = stale.locator("li[data-dish-id]").nth(2).getByRole("button", { name: /^Add / });
    await expect(staleAdd).toBeEnabled();
    const empty = await cart();
    await sendAndWaitForReply(page, "No dairy, keep it under ₹200 within my current quota");
    await expect(page.getByText("Do you mean your food budget or your AI usage allowance?", { exact: true })).toBeVisible();
    await expect(cards).toHaveCount(0);
    await staleAdd.click();
    await expect(stale.getByRole("alert").filter({ hasText: /choices changed/i })).toBeVisible();
    expect(await cart()).toEqual(empty);
    await stale.close();
    await page.reload();
    await sendAndWaitForReply(page, "Add the third one");
    await expect(page.getByText(/which.*(?:dish|item)|displayed (?:dish|choice)|recommendation/i).last()).toBeVisible();
    expect(await cart()).toEqual(empty);
    expect((await orders()).total_count).toBe(0);

    await page.getByRole("button", { name: "New chat" }).click();
    await sendAndWaitForReply(page, search);
    await expect(cards.nth(2)).toBeVisible();
    await sendAndWaitForReply(page, "Add the third one");
    await expect.poll(async () => (await cart()).items.length).toBe(1);
    await sendAndWaitForReply(page, "Checkout");
    await expect(quote).toBeVisible();
    await sendAndWaitForReply(page, "Haan agar dairy nahi hai");
    await expect(quote).toHaveCount(0);
    await sendAndWaitForReply(page, "Checkout");
    await expect(page.getByRole("alert").filter({ hasText: /dairy/i })).toBeVisible();
    expect((await orders()).total_count).toBe(0);

    await sendAndWaitForReply(page, "Clear my cart");
    await expect.poll(async () => (await cart()).items.length).toBe(0);
    await sendAndWaitForReply(page, search);
    await expect(cards.first()).toBeVisible();
    await cards.first().getByRole("button", { name: /^Add / }).click();
    await expect.poll(async () => (await cart()).items.length).toBe(1);
    await sendAndWaitForReply(page, "Checkout");
    await expect(quote).toBeVisible();
    await sendAndWaitForReply(page, "Haan, order kar do?!");
    await expect(quote).toBeVisible();
    await expect(page.getByText(/displayed checkout action/i)).toBeVisible();
    expect((await orders()).total_count).toBe(0);
    await quote.getByRole("button", { name: "Approve this quote" }).click();
    const tracking = page.getByRole("region", { name: "Live order tracking" });
    await expect(tracking).toBeVisible();
    await sendAndWaitForReply(page, "Order cancel kar do?!");
    await expect(page.getByText(/would you like to cancel/i)).toBeVisible();
    expect((await orders()).items[0].status).not.toBe("CANCELLED");
  });
}

test("a fresh chat discovers constrained biryani without model recovery", async ({ page }) => {
  await onboard(page, {
    city: "Hyderabad", budget: 500,
    beforeSave: async () => {
      await page.getByLabel("Diet", { exact: true }).selectOption("nonveg");
      await page.getByRole("checkbox", { name: "Peanuts" }).uncheck();
    },
  });
  await page.goto("/genie");
  const cart = async () => (await page.request.get("/api/commerce/cart")).json();
  const before = await cart();
  expect(before.items).toHaveLength(0);
  await sendAndWaitForReply(page, "Show me vegetarian biryani under ₹300 without peanuts");
  const cards = page.locator("li[data-dish-id]");
  await expect(cards.first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Refresh conversation and cart" })).toHaveCount(0);
  await expect(page.getByText(/model is unavailable/i)).toHaveCount(0);
  expect(await cart()).toEqual(before);
  const first = await cards.first().getAttribute("data-dish-id");
  expect(first).toBeTruthy();
  await page.reload();
  await expect(cards.first()).toHaveAttribute("data-dish-id", first!);
  await sendAndWaitForReply(page, "Add the first one");
  const added = await cart();
  expect(added.items).toHaveLength(1);
  expect(added.items[0].dish.dish_id).toBe(first);
  expect(added.items[0].dish.veg_type).toBe("veg");
  expect(added.items[0].dish.allergens).not.toContain("peanut");
  expect(added.total_paise).toBeLessThanOrEqual(30000);
  expect((await (await page.request.get("/api/commerce/orders")).json()).total_count).toBe(0);
});
