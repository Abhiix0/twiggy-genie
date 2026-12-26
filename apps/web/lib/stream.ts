import { lifecycle, type Cart, type Dish, type Order, type Pending, type Tracking } from "./commerce.ts";

type Recommendation = Dish & { restaurant_name: string };
type Payloads = {
  text_delta: { delta: string };
  tool_started: { call_id: number; name: string };
  tool_completed: { call_id: number; name: string; duration_ms: number; safe_summary: string; ok: boolean };
  recommendations: { items: Recommendation[]; alternatives?: boolean; portions?: number };
  cart_updated: Cart;
  confirmation_required: Pending;
  order_placed: Order;
  order_status: Order;
  clarification_required: { question: string };
  error: { code: string; message: string; retryable: boolean };
  done: { outcome: string };
};
export type GenieEvent = {
  [K in keyof Payloads]: { type: K; seq: number; trace_id: string; turn_id: string; conversation_id: string; payload: Payloads[K] };
}[keyof Payloads];
type Frame = Record<string, unknown>;
function record(v: unknown): v is Frame { return Boolean(v && typeof v === "object" && !Array.isArray(v)); }
const number = (v: unknown) => typeof v === "number" && Number.isFinite(v);
const strings = (v: unknown) => Array.isArray(v) && v.every((i) => typeof i === "string");
const values = (obj: Frame, names: string[]) => names.every((name) => typeof obj[name] === "string");
const numeric = (obj: Frame, names: string[]) => names.every((name) => number(obj[name]));
const array = (v: unknown, predicate: (v: unknown) => boolean) => Array.isArray(v) && v.every(predicate);
const dish = (v: unknown) => record(v) && values(v, ["dish_id", "name", "restaurant_id", "veg_type"]) &&
  numeric(v, ["price_paise", "eta_minutes", "rating", "spice_level"]) && typeof v.available === "boolean" &&
  typeof v.jain_friendly === "boolean" && strings(v.allergens);
const line = (v: unknown) => record(v) && values(v, ["dish_id", "name"]) && numeric(v, ["quantity", "line_total_paise"]);
const check = (v: unknown) => record(v) && values(v, ["code", "message"]) && typeof v.passed === "boolean";
const order = (v: Frame) => values(v, ["order_id", "status", "restaurant_name"]) &&
  numeric(v, ["total_paise", "eta_minutes", "remaining_minutes"]) && array(v.items, line) &&
  array(v.events, (e) => record(e) && values(e, ["at", "status"]));
const stages = ["ordinary", "budget", "high_value", "placing", "uncertain"];
const validators: Record<keyof Payloads, (v: Frame) => boolean> = {
  text_delta: (v) => values(v, ["delta"]),
  tool_started: (v) => values(v, ["name"]) && numeric(v, ["call_id"]),
  tool_completed: (v) => values(v, ["name", "safe_summary"]) && numeric(v, ["call_id", "duration_ms"]) && typeof v.ok === "boolean",
  recommendations: (v) => array(v.items, (i) => dish(i) && record(i) && typeof i.restaurant_name === "string") &&
    (v.portions === undefined || (typeof v.portions === "number" && Number.isInteger(v.portions) && v.portions >= 1 && v.portions <= 50)),
  cart_updated: (v) => values(v, ["cart_id"]) && numeric(v, ["version", "total_paise", "default_budget_paise", "budget_remaining_paise"]) &&
    (v.eta_minutes === null || number(v.eta_minutes)) && array(v.checks, check) &&
    array(v.items, (i) => record(i) && dish(i.dish) && numeric(i, ["quantity", "line_total_paise"])),
  confirmation_required: (v) => values(v, ["preview_id", "expires_at"]) && stages.includes(String(v.stage)) && record(v.quote) &&
    values(v.quote, ["restaurant_name"]) && numeric(v.quote, ["cart_version", "profile_version", "total_paise", "eta_minutes", "default_budget_paise"]) &&
    typeof v.quote.requires_budget_override === "boolean" && typeof v.quote.requires_high_value_confirmation === "boolean" &&
    record(v.quote.delivery_address) && values(v.quote.delivery_address, ["address_text"]) &&
    array(v.quote.items, line) && array(v.quote.checks, check),
  order_placed: order,
  order_status: order,
  clarification_required: (v) => values(v, ["question"]),
  error: (v) => values(v, ["code", "message"]) && typeof v.retryable === "boolean",
  done: (v) => values(v, ["outcome"]),
};

function eventFields(text: string) {
  let name = "";
  const data: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return { name, data };
}

function frame(text: string, conversationId: string) {
  const { name, data } = eventFields(text);
  if (!data.length) return null;
  if (name && !Object.hasOwn(validators, name)) return null;
  const parsed: unknown = JSON.parse(data.join("\n"));
  if (!record(parsed) || parsed.conversation_id !== conversationId ||
      !values(parsed, ["type", "conversation_id", "trace_id", "turn_id"]) ||
      typeof parsed.seq !== "number" || !Number.isSafeInteger(parsed.seq) || parsed.seq < 1 ||
      (name && parsed.type !== name)) throw new Error("Invalid stream envelope");
  if (!Object.hasOwn(validators, String(parsed.type))) return null;
  if (!record(parsed.payload) || !validators[parsed.type as keyof Payloads](parsed.payload)) throw new Error("Invalid stream payload");
  return parsed as GenieEvent;
}

async function* eventFrames(response: Response) {
  if (!response.headers.get("content-type")?.includes("text/event-stream") || !response.body) {
    throw new Error("Genie did not open an event stream");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let buffer = "";
  try {
    while (true) {
      const part = await reader.read();
      buffer += decoder.decode(part.value, { stream: !part.done });
      let match: RegExpExecArray | null;
      while ((match = /\r?\n\r?\n/.exec(buffer))) {
        if (match.index > 524288) throw new Error("Genie event too large");
        const text = buffer.slice(0, match.index);
        buffer = buffer.slice(match.index + match[0].length);
        yield text;
      }
      if (buffer.length > 524288) throw new Error("Genie event too large");
      if (part.done) break;
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function readGenieStream(response: Response, conversationId: string, receive: (event: GenieEvent) => void) {
  let previous = 0;
  let turn = response.headers.get("x-turn-id");
  for await (const text of eventFrames(response)) {
    const event = frame(text, conversationId);
    if (!event) continue;
    if (event.seq <= previous || (turn && event.turn_id !== turn)) throw new Error("Events do not belong to this turn");
    previous = event.seq;
    turn = event.turn_id;
    receive(event);
    if (event.type === "done") return;
  }
  throw new Error("The stream ended before the turn completed");
}

export async function readOrderStream(response: Response, orderId: string, receive: (order: Tracking) => boolean) {
  const statuses = new Set<string>([...lifecycle, "CANCELLED"]);
  for await (const text of eventFrames(response)) {
    const { name, data } = eventFields(text);
    if (name === "unavailable") throw new Error("Order tracking interrupted");
    if (name !== "snapshot" || !data.length) continue;
    const snapshot: unknown = JSON.parse(data.join("\n"));
    if (!record(snapshot) || snapshot.order_id !== orderId || !values(snapshot, ["restaurant_name", "status"]) ||
      !statuses.has(String(snapshot.status)) || !numeric(snapshot, ["total_paise", "remaining_minutes"]) ||
      typeof snapshot.cancellable !== "boolean" || !array(snapshot.items, line) ||
      !array(snapshot.events, (event) => record(event) && typeof event.at === "string" && statuses.has(String(event.status)))) {
      throw new Error("Invalid order snapshot");
    }
    if (receive(snapshot as Tracking)) return;
  }
}
