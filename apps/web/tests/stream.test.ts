import assert from "node:assert/strict";
import test from "node:test";
import { readGenieStream } from "../lib/stream.ts";

function event(type: string, seq: number, payload: object, conversation = "chat") {
  return "event: " + type + "\r\ndata: " + JSON.stringify({
    type, seq, trace_id: "trace", conversation_id: conversation, turn_id: "turn", payload,
  }) + "\r\n\r\n";
}

function response(text: string, split = false) {
  const bytes = new TextEncoder().encode(text);
  return new Response(new ReadableStream<Uint8Array>({
    start(controller) {
      if (split) for (let at = 0; at < bytes.length; at += 1) controller.enqueue(bytes.slice(at, at + 1));
      else controller.enqueue(bytes);
      controller.close();
    },
  }), { headers: { "Content-Type": "text/event-stream", "X-Turn-Id": "turn" } });
}

test("streams split UTF-8 and CRLF, multiple events and heartbeat comments", async () => {
  for (const split of [true, false]) {
    const types: string[] = [];
    const stream = response(": heartbeat\r\n\r\n" + event("text_delta", 1, { delta: "₹249 🌶️" })
      + event("unknown_future", 2, { value: true }) + event("done", 3, { outcome: "completed" }), split);
    await readGenieStream(stream, "chat", (entry) => {
      if (entry.type === "text_delta") assert.equal(entry.payload.delta, "₹249 🌶️");
      types.push(entry.type);
    });
    assert.deepEqual(types, ["text_delta", "done"]);
  }
});

test("does not accept stale conversations, malformed payloads or incomplete SSE", async () => {
  await assert.rejects(readGenieStream(response(event("done", 1, { outcome: "completed" }, "foreign")), "chat", () => {}), /envelope/);
  await assert.rejects(readGenieStream(response(event("text_delta", 1, { delta: 100 })), "chat", () => {}), /payload/);
  await assert.rejects(readGenieStream(response(event("text_delta", 1, { delta: "text" })), "chat", () => {}), /before the turn completed/);
});
