"use client";

import { ArrowUp, CircleStop, List, Mic, Plus, ShoppingBag, Square, Volume2, VolumeX, X } from "lucide-react";
import Link from "next/link";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, api, errorText, request } from "../lib/api";
import { inr, type Conversation, type Dish, type History, type Tracking, type Pending as PendingQuote, type Trace, type Turn } from "../lib/commerce";
import { readGenieStream } from "../lib/stream";
import { useGenieSpeech } from "../lib/genie-speech";
import { CartPanel } from "./cart-panel";
import { QuoteDetails, useExpired } from "./checkout";
import { GenieTracking } from "./genie-tracking";
import { useSession } from "./session";
import { DishCard, GenieArt, Notice, PanelEmpty, Pending, Protected } from "./ui";

const recommendationOrdinals = ["first", "second", "third", "fourth", "fifth", "sixth"];

const tools: Record<string, string> = {
  search_restaurants: "Searching restaurants", get_menu: "Reading the menu", view_cart: "Checking your cart",
  add_to_cart: "Adding to your cart", update_cart_item: "Updating quantity", remove_from_cart: "Removing a dish",
  replace_cart_item: "Replacing a dish", clear_cart: "Clearing your cart", preview_order: "Preparing your quote",
  place_order: "Submitting the order", track_order: "Checking your order", cancel_order: "Cancelling the order",
  list_orders: "Reading your recent orders",
  meal_recommendations: "Finding eligible meal picks",
};
const stageLabel = { ordinary: "Approve this quote", budget: "Approve budget overage", high_value: "Confirm high-value order" } as const;
const stageAction = { ordinary: "approve", budget: "approve_budget", high_value: "approve_high_value" } as const;
const basePath = "genie/conversations";
type Rec = Dish & { restaurant_name: string };
type Draft = { user: string | null; text: string; tools: Trace[]; turnId?: string };

function ToolTrace({ traces }: { traces: Trace[] }) {
  if (!traces.length) return null;
  return <details className="tool-trace"><summary><List size={17} /> Tool activity ({traces.length})</summary>
    <ul>{traces.map(({ sequence, name, duration_ms, outcome }) => <li key={sequence}>
      <span>{tools[name] ?? "Checking commerce data"}</span><span>{outcome === "ok" ? "Complete" : outcome === "running" ? "Working…" : "Needs attention"}{duration_ms > 0 ? " · " + duration_ms + " ms" : ""}</span>
    </li>)}</ul></details>;
}

function PendingApproval({ pending, busy, submit }: { pending: PendingQuote; busy: boolean; submit: (id: string, action: string) => void }) {
  const { cart, profile } = useSession();
  const expired = useExpired(pending.expires_at);
  const stage = pending.stage;
  const actionable = stage === "ordinary" || stage === "budget" || stage === "high_value";
  const stale = (cart !== null && cart.version !== pending.quote.cart_version) ||
    (profile !== null && profile.version !== pending.quote.profile_version);
  return <section className="pending-quote panel" aria-label="Genie checkout approval">
    <h2>{actionable ? stageLabel[stage] : "Checking placement outcome"}</h2>
    <QuoteDetails quote={pending.quote} expires={pending.expires_at} />
    {actionable && (expired || stale) && <Notice message="This quote is outdated. Ask Genie to preview your current cart again." />}
    {actionable ? <div className="actions"><button className="button secondary" disabled={busy} onClick={() => submit(pending.preview_id, "reject")}>Dismiss quote</button>
      <button className="button accent" disabled={busy || expired || stale} onClick={() => {
        if (Date.now() < Date.parse(pending.expires_at)) submit(pending.preview_id, stageAction[stage]);
      }}>{stageLabel[stage]}</button></div> :
      <Link className="button secondary" href="/orders">Check order history</Link>}
  </section>;
}

function ChatTurn({ turn, play }: { turn: Turn; play?: (text: string, source?: string) => void }) {
  return <div className="turn">
    {turn.user && <p className="bubble user">{turn.user}</p>}
    {turn.assistant && <p className="bubble assistant">{turn.assistant}</p>}
    {turn.assistant && turn.status === "completed" && play && <button className="text-button reply-audio"
      type="button" aria-label="Play response" onClick={() => play(turn.assistant!, turn.user ?? undefined)}>
      <Volume2 size={16} /> Play response
    </button>}
    {!turn.assistant && turn.status === "running" && <p className="bubble assistant">Waiting for the server to finish this turn.</p>}
    <ToolTrace traces={turn.tools} />
  </div>;
}

function Workspace() {
  const session = useSession();
  const [list, setList] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [overlay, setOverlay] = useState<Draft | null>(null);
  const [liveCards, setLiveCards] = useState<{ items: Rec[]; portions?: number } | null>(null);
  const [liveStatus, setLiveStatus] = useState<Tracking | null>(null);
  const [liveQuote, setLiveQuote] = useState<PendingQuote | null>(null);
  const [input, setInput] = useState("");
  const voiceDraft = useRef(false);
  const speech = useGenieSpeech((transcript) => {
    voiceDraft.current = true;
    setInput(transcript);
  });
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [problem, setProblem] = useState("");
  const [turnStatus, setTurnStatus] = useState("");
  const [reconciling, setReconciling] = useState(false);
  const [listing, setListing] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const creation = useRef(false);
  const selection = useRef<string | null>(null);
  const activeTurn = useRef<string | null>(null);
  const messages = useRef<HTMLDivElement>(null);
  const layout = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLFormElement>(null);
  const follow = useRef(true);
  const requestCount = useRef(0);

  const loadList = useCallback(async (signal?: AbortSignal) => {
    try {
      const values = await api<Conversation[]>(basePath + "?limit=30", { signal });
      if (signal?.aborted) return;
      setList(values);
      if (selection.current === null && values.length) {
        selection.current = values[0].id;
        setSelected(values[0].id);
      }
    } catch (error) {
      if (!signal?.aborted) setProblem(errorText(error));
    } finally { if (!signal?.aborted) setListing(false); }
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    void loadList(abort.signal);
    return () => abort.abort();
  }, [loadList]);

  useEffect(() => {
    if (!session.draft) return;
    const draft = session.draft;
    const id = window.setTimeout(() => { setInput(draft); session.setDraft(""); }, 0);
    return () => window.clearTimeout(id);
  }, [session.draft, session.setDraft]);

  const loadHistory = useCallback(async (id: string, signal?: AbortSignal) => {
    const count = ++requestCount.current;
    try {
      const value = await api<History>(basePath + "/" + id + "?limit=40", { signal });
      if (count === requestCount.current && selection.current === id && !signal?.aborted) {
        setHistory(value);
        setLiveQuote(value.conversation.pending);
        return true;
      }
    } catch (error) {
      if (count === requestCount.current && selection.current === id && !signal?.aborted) setProblem(errorText(error));
    } finally { if (count === requestCount.current && !signal?.aborted) setHistoryLoading(false); }
    return false;
  }, []);

  useEffect(() => {
    if (!selected) return;
    const abort = new AbortController();
    void loadHistory(selected, abort.signal);
    return () => abort.abort();
  }, [selected, loadHistory]);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const sync = () => {
      if (!layout.current) return;
      const keyboard = window.matchMedia("(max-width: 767px)").matches &&
        window.innerHeight - viewport.height > 120 && composer.current?.contains(document.activeElement);
      layout.current.dataset.keyboard = keyboard ? "open" : "closed";
      layout.current.style.setProperty("--genie-visible-height", `${Math.round(viewport.height)}px`);
      if (keyboard) composer.current?.scrollIntoView({ block: "nearest" });
    };
    viewport.addEventListener("resize", sync);
    return () => viewport.removeEventListener("resize", sync);
  }, []);
  useEffect(() => {
    const viewport = messages.current;
    if (viewport && follow.current) viewport.scrollTop = viewport.scrollHeight;
  }, [overlay, liveCards, liveQuote, liveStatus, history]);

  const select = (id: string) => {
    if (selection.current === id) return;
    controller.current?.abort();
    controller.current = null;
    activeTurn.current = null;
    speech.cancelListening();
    speech.stopSpeaking();
    if (voiceDraft.current) { voiceDraft.current = false; setInput(""); }
    follow.current = true;
    selection.current = id;
    setSelected(id); setBusy(false); setProblem(""); setHistory(null); setHistoryLoading(true);
    setOverlay(null); setLiveCards(null); setLiveStatus(null); setLiveQuote(null);
    setTurnStatus(""); setReconciling(false);
    void session.reloadCart();
  };

  const create = async () => {
    if (creation.current || controller.current) return;
    creation.current = true;
    speech.cancelListening();
    speech.stopSpeaking();
    setCreating(true);
    try {
      const created = await api<Conversation>(basePath, { method: "POST", body: { title: "Meal planning" } });
      setList((previous) => [created, ...previous]);
      select(created.id);
    } finally {
      creation.current = false;
      setCreating(false);
    }
  };

  const stop = async () => {
    const id = selection.current;
    const turn = activeTurn.current;
    const current = controller.current;
    current?.abort();
    if (id && turn) {
      try { await api(basePath + "/" + id + "/turns/" + turn + "/cancel", { method: "POST" }); }
      catch { /* Abort and reconcile even if the cancel response was interrupted. */ }
    }
  };

  const start = async (text?: string, approve?: { preview_id: string; action: string }, fromVoice = false, expectedVersion?: number) => {
    if (controller.current || creation.current) return;
    speech.cancelListening();
    speech.stopSpeaking();
    const active = new AbortController();
    controller.current = active;
    follow.current = true;
    setBusy(true); setProblem(""); setTurnStatus(""); setLiveCards(null);
    let id = selection.current;
    try {
      if (!id) {
        const created = await api<Conversation>(basePath, { method: "POST", body: { title: "Meal planning" }, signal: active.signal });
        id = created.id;
        selection.current = id;
        setSelected(id); setList((previous) => [created, ...previous]);
      }
      const room = id;
      setOverlay({ user: text ?? null, text: "", tools: [] });
      if (text) { setInput(""); voiceDraft.current = false; }
      const response = await request("/api/commerce/" + basePath + "/" + room + (approve ? "/approve" : "/messages"), {
        method: "POST", body: { request_id: crypto.randomUUID(), ...(approve ?? {
          text, ...(fromVoice ? { source: "voice" } : {}), expected_version: expectedVersion,
        }) }, signal: active.signal,
      });
      activeTurn.current = response.headers.get("x-turn-id");
      const turnId = activeTurn.current;
      let completedText = "";
      if (turnId) setOverlay((value) => value ? { ...value, turnId } : value);
      await readGenieStream(response, room, (event) => {
        if (controller.current !== active || selection.current !== room) return;
        switch (event.type) {
          case "text_delta":
            completedText += event.payload.delta;
            setOverlay((value) => value ? { ...value, text: value.text + event.payload.delta } : value);
            break;
          case "tool_started":
            setOverlay((value) => value ? { ...value, tools: [...value.tools, { sequence: event.payload.call_id, name: event.payload.name, duration_ms: 0, outcome: "running" }] } : value);
            break;
          case "tool_completed":
            setOverlay((value) => value ? { ...value, tools: value.tools.map((step) => step.sequence === event.payload.call_id ?
              { ...step, duration_ms: event.payload.duration_ms, outcome: event.payload.ok ? "ok" : event.payload.safe_summary } : step) } : value);
            break;
          case "recommendations":
            setLiveCards(event.payload);
            break;
          case "cart_updated": session.acceptCart(event.payload); break;
          case "confirmation_required": setLiveQuote(event.payload); break;
          case "order_placed":
          case "order_status":
            setLiveStatus(event.payload);
            if (event.type === "order_placed") setLiveQuote(null);
            break;
          case "error": setProblem(event.payload.message); setTurnStatus("Request failed"); break;
          case "done":
            if (event.payload.outcome === "completed" && speech.enabled) speech.speak(completedText, text);
            setTurnStatus(event.payload.outcome === "completed" ? "Response complete" :
              event.payload.outcome === "cancelled" ? "Response stopped" : "Check conversation state");
            break;
        }
      });
    } catch (error) {
      if (controller.current === active) {
        setTurnStatus(active.signal.aborted ? "Response stopped" : "Check conversation state");
        setProblem(active.signal.aborted ?
        "Generation stopped. Check conversation history and the cart before retrying." :
        error instanceof ApiError ? errorText(error) : "The stream was interrupted. Check your cart and history before retrying.");
      }
    } finally {
      if (controller.current === active) {
        setReconciling(true);
        const [restored] = await Promise.all([
          id && selection.current === id ? loadHistory(id) : Promise.resolve(false), session.reloadCart(),
        ]);
        if (controller.current === active) {
          controller.current = null; activeTurn.current = null; setBusy(false); setReconciling(false);
          setOverlay(null);
          if (restored) setLiveCards(null);
          void loadList();
        }
      }
    }
  };

  const send = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = input.trim();
    if (text && !busy && speech.activity === "idle") void start(text, undefined, voiceDraft.current);
  };
  const turns = history?.conversation.id === selected
    ? history.turns.filter((turn) => turn.id !== overlay?.turnId) : [];
  const cards = liveCards?.items ?? history?.recommendations ?? [];
  const portions = liveCards?.portions ?? history?.recommendation_portions ?? 1;
  const trackingId = liveStatus?.order_id ?? history?.conversation.last_order_id;
  return <div className="genie-layout" ref={layout}>
    <section className="panel chat">
      <header className="chat-heading"><GenieArt size={120} /><div><h1>Your wish, <em>my dish.</em></h1><p>Tell Genie what you’re craving.</p></div>
        <button type="button" className="button secondary round speaker-toggle" aria-label="Spoken replies"
          aria-pressed={speech.enabled} title="Spoken replies" onClick={speech.togglePlayback}>
          {speech.enabled ? <Volume2 size={18} /> : <VolumeX size={18} />}
        </button>
        {speech.speaking && <button className="button secondary small" aria-label="Stop speaking" onClick={speech.stopSpeaking}><Square size={14} /></button>}
      </header>
      <div className="conversation-bar">
        <label className="sr-only" htmlFor="conversation">Conversation history</label>
        <select id="conversation" aria-label="Conversation history" value={selected ?? ""} onChange={(event) => select(event.target.value)} disabled={listing}>
          <option value="" disabled>{listing ? "Loading conversations…" : "Choose a conversation"}</option>
          {list.map((room) => <option key={room.id} value={room.id}>{room.title} · {new Date(room.updated_at).toLocaleString("en-IN", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</option>)}
        </select>
        <button className="button secondary small" disabled={busy || creating} onClick={() => void create().catch((error: unknown) => setProblem(errorText(error)))}><Plus size={17} /> New chat</button>
      </div>
      <div ref={messages} className="chat-content" aria-label="Conversation messages" tabIndex={0} onScroll={(event) => {
        const viewport = event.currentTarget;
        follow.current = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 48;
      }}>
        {historyLoading && <Pending label="Loading conversation" />}
        {!historyLoading && !turns.length && !overlay && <PanelEmpty title="What sounds good?" art={
          <Image className="genie-empty-art" src="/food/decor/veggie-friends.webp" alt="" width={896} height={600} sizes="150px" />
        }>
          <div className="actions">{["Something vegetarian under ₹500", "Find a quick dinner", "Show my cart"].map((hint) =>
            <button className="button secondary small" key={hint} onClick={() => setInput(hint)}>{hint}</button>)}</div>
        </PanelEmpty>}
        {turns.map((turn) => <ChatTurn key={turn.id} turn={turn} play={speech.enabled ? speech.speak : undefined} />)}
        {overlay && <div className="turn">
          {overlay.user && <p className="bubble user">{overlay.user}</p>}
          <p className="bubble assistant" aria-live="polite">{overlay.text || "Working on your request…"}</p>
          <ToolTrace traces={overlay.tools} />
        </div>}
        {cards.length > 0 && <section className="stack compact-stack"><h2>From the catalogue</h2>
          {portions > 1 && <p className="help">Options for {portions} portions. Card prices are per portion.</p>}
          <ol className="card-grid chat-cards recommendation-list">
            {cards.map((dish, index) => <li key={dish.dish_id} data-dish-id={dish.dish_id}><span className="recommendation-number" aria-label={`Recommendation ${index + 1}`}>{index + 1}</span>
              <DishCard dish={dish} restaurant={dish.restaurant_name} disabled={busy || !history}
                onAdd={() => { if (history) void start(`Add the ${recommendationOrdinals[index]} one`, undefined, false, history.conversation.version); }} /></li>)}
          </ol><p className="help">Illustrative food imagery. Check listed allergens before ordering.</p>
          {!busy && cards.length > 1 && <button className="text-button" onClick={() => setInput("Add the second one")}>Add the second one</button>}</section>}
        {liveQuote && <PendingApproval pending={liveQuote} busy={busy} submit={(preview_id, action) => void start(undefined, { preview_id, action })} />}
        {trackingId && <GenieTracking key={trackingId} id={trackingId} seed={liveStatus} />}
        <Notice message={problem} retryLabel={selected ? "Refresh conversation and cart" : "Reload conversations"}
          retry={selected ? () => { setProblem(""); void loadHistory(selected); void session.reloadCart(); } : () => void loadList()} />
      </div>
      {(turnStatus || reconciling) && <p className="help turn-status" role="status">{reconciling ? "Refreshing your conversation and cart…" : turnStatus}</p>}
      {speech.activity !== "idle" && <div className="voice-feedback row" role="status">
        <span className="listening-dot" aria-hidden="true" />
        <span>{speech.activity === "listening" ? "Listening…" : "Finishing…"} {speech.interim}</span>
      </div>}
      {speech.message && <p className="help voice-feedback" role="status">{speech.message}</p>}
      <form className="composer" ref={composer} onSubmit={send}>
        <button type="button" className="button secondary round voice-mic"
          aria-label={speech.activity === "idle" ? "Start microphone" : "Stop listening"}
          aria-describedby="genie-speech-privacy" disabled={busy || listing || historyLoading || speech.activity === "finishing"}
          onClick={speech.activity === "idle" ? speech.listen : speech.finishListening}>
          {speech.activity === "idle" ? <Mic size={18} /> : <Square size={16} />}
        </button>
        <span id="genie-speech-privacy" className="sr-only">Your browser may send audio to its speech service. Twiggy receives only transcripts you send.</span>
        {speech.activity !== "idle" && <button type="button" className="button secondary round voice-cancel" aria-label="Cancel recording" onClick={speech.cancelListening}><X size={17} /></button>}
        <textarea aria-label="Message Genie" placeholder="Tell Genie what you crave…" value={input} rows={1} maxLength={2000}
          onChange={(event) => { if (speech.activity !== "idle") speech.cancelListening(); setInput(event.target.value); }} onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault(); if (input.trim() && !busy && speech.activity === "idle") void start(input.trim(), undefined, voiceDraft.current);
            }
          }} />
        {busy ? <button className="button primary round" type="button" aria-label="Stop generation" onClick={() => void stop()}><CircleStop size={20} /></button> :
          <button className="button primary round" aria-label="Send message" disabled={creating || !input.trim() || speech.activity !== "idle"}><ArrowUp size={21} /></button>}
      </form>
      <div className="voice-preference row"><label htmlFor="genie-speech-language">Mic language</label>
        <select id="genie-speech-language" value={speech.language} disabled={speech.activity !== "idle"}
          onChange={(event) => speech.setLanguage(event.target.value === "hi-IN" ? "hi-IN" : "en-IN")}>
          <option value="en-IN">English (India)</option><option value="hi-IN">Hindi (India)</option>
        </select>
        <details><summary>Mic privacy</summary><p>Your browser may process audio using its speech service. Twiggy receives only transcripts you send.</p></details>
      </div>
      <button className="genie-cart-button button accent" onClick={() => session.setSheetOpen(true)}><ShoppingBag size={18} />
        {session.cart ? "Open cart · " + inr(session.cart.total_paise) : "Open cart"}</button>
    </section>
    <div className="genie-aside"><CartPanel onReview={() => void start("Checkout")} /></div>
  </div>;
}

export function GeniePage() { return <Protected><Workspace /></Protected>; }
