import { expect, test, type Page } from "@playwright/test";
import { addFirst, onboard, openRestaurant, screenshot, send } from "./support";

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
  await send(page, "Show my cart");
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
  await send(page, "Bhai ₹850 ke andar veg dikhao");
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
  await send(page, "Checkout");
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
