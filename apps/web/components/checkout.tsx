"use client";

import { AlertTriangle, ArrowRight, Clock3, MapPin, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, errorText } from "../lib/api";
import { inr, minutes, statusText, type Order, type Page, type Preview, type Quote } from "../lib/commerce";
import { dishImage } from "../lib/catalogue-images";
import { CartPanel } from "./cart-panel";
import { ScreenTitle } from "./discovery";
import { useSession } from "./session";
import { CatalogueImage, Checks, Modal, Notice, Protected } from "./ui";

export function QuoteDetails({ quote, expires }: { quote: Quote; expires: string }) {
  return <div className="stack compact-stack">
    <div className="quote-head">
      <h3>{quote.restaurant_name}</h3>
      <div className="facts"><span><MapPin size={16} />{quote.delivery_address.address_text}</span><span><Clock3 size={16} />{minutes(quote.eta_minutes)}</span></div>
    </div>
    <ul className="quote-lines">
      {quote.items.map((line) => <li className="row between" key={line.dish_id}><span className="row"><CatalogueImage src={dishImage(line.dish_id)} alt="" className="line-thumb" sizes="48px" />{line.quantity} × {line.name}</span><strong>{inr(line.line_total_paise)}</strong></li>)}
    </ul>
    <div className="row between total"><span>Order total</span><strong>{inr(quote.total_paise)}</strong></div>
    {quote.requires_budget_override && <div className="check warn"><AlertTriangle size={18} />
      <span>Above your default budget by <strong>{inr(quote.total_paise - quote.default_budget_paise)}</strong>. Separate approval is required.</span>
    </div>}
    {quote.requires_high_value_confirmation && <div className="check warn"><ShieldCheck size={18} /> A separate high-value confirmation is required.</div>}
    <Checks checks={quote.checks} explicit={quote.active_constraints?.max_total_paise != null || quote.active_constraints?.max_eta_minutes != null} />
    <small className="muted">Quote expires at {new Date(expires).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit" })}.</small>
  </div>;
}

export function useExpired(expires?: string) {
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!expires) return;
    const tick = () => setNow(Date.now());
    const delay = window.setTimeout(tick, 0);
    const timer = window.setInterval(tick, 1000);
    return () => { window.clearTimeout(delay); window.clearInterval(timer); };
  }, [expires]);
  return expires ? now >= Date.parse(expires) : false;
}

function ManualCheckout() {
  const router = useRouter();
  const { cart, profile, reloadCart, notify } = useSession();
  const [preview, setPreview] = useState<Preview | null>(null);
  const [stage, setStage] = useState<"ordinary" | "budget" | "high">("ordinary");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [recentOrder, setRecentOrder] = useState<Order | null>(null);
  const gate = useRef(false);
  const expired = useExpired(preview?.expires_at);
  const stale = preview !== null && (cart?.version !== preview.cart_version || profile?.version !== preview.profile_version);

  const makePreview = async () => {
    if (!cart || gate.current) return;
    gate.current = true; setBusy(true); setProblem(""); setUncertain(false); setRecentOrder(null);
    try {
      setPreview(await api<Preview>("cart/preview", { method: "POST", body: { expected_version: cart.version } }));
      setStage("ordinary");
    } catch (error) { setProblem(errorText(error)); await reloadCart(); }
    finally { setBusy(false); gate.current = false; }
  };

  const approve = async () => {
    if (!preview || expired || stale || gate.current || Date.now() >= Date.parse(preview.expires_at)) return;
    if (stage === "ordinary" && preview.requires_budget_override) { setStage("budget"); return; }
    gate.current = true; setBusy(true); setProblem("");
    let startedPlacement = false;
    try {
      const consent = await api<{ state: "approved" | "high_value_required" }>("cart/confirm", { method: "POST", body: {
        confirmation_id: preview.confirmation_id, approve: true,
        approve_budget_override: stage === "budget",
        approve_high_value: stage === "high",
      } });
      if (consent.state === "high_value_required") { setStage("high"); return; }
      if (consent.state !== "approved") throw new Error("Unexpected consent response");
      startedPlacement = true;
      const order = await api<Order>("orders", { method: "POST", body: { confirmation_id: preview.confirmation_id } });
      setPreview(null);
      await reloadCart();
      notify("Simulated order placed.");
      router.push("/orders/" + order.order_id);
    } catch (error) {
      setProblem(errorText(error));
      const needsReconciliation = startedPlacement && (!(error instanceof ApiError) || !error.status || error.status >= 500 ||
        error.code === "CONFIRMATION_USED");
      setUncertain(needsReconciliation);
      setPreview(null);
      await reloadCart();
      if (needsReconciliation) {
        try {
          const orders = await api<Page<Order>>("orders?limit=1");
          setRecentOrder(orders.items[0] ?? null);
        } catch { /* Let the user check history when the connection returns. */ }
      }
    } finally { setBusy(false); gate.current = false; }
  };

  return <div className="checkout-shell">
    <ScreenTitle title="Checkout">Review your cart and delivery details.</ScreenTitle>
    <Notice message={problem} />
    {uncertain && <div className="notice stack compact-stack"><p>Check <Link href="/orders">order history</Link> before trying to submit again.</p>
      {recentOrder && <Link href={"/orders/" + recentOrder.order_id}>Most recent order · {recentOrder.restaurant_name} · {statusText[recentOrder.status]}</Link>}
    </div>}
    <div className="two-columns checkout-layout">
      <CartPanel mode="page" onReview={() => void makePreview()} />
      <aside className="panel form-panel">
        <div className="icon-tile"><MapPin /></div><h2>Delivery details</h2>
        <p>{profile?.address_text}</p>
        <p>{profile?.coordinate_source === "demo_city_center" ? "Approximate ETA from the city centre" : "ETA from your saved location"}</p>
        <Link className="text-button" href="/profile#delivery-location">Edit delivery details <ArrowRight size={17} /></Link>
      </aside>
    </div>
    {preview && <Modal title={stage === "budget" ? "Approve budget overage" : stage === "high" ? "Confirm high-value order" : "Review your order"}
      close={() => { if (!busy) setPreview(null); }}>
      <QuoteDetails quote={preview} expires={preview.expires_at} />
      {(stale || expired) && <Notice message="This preview is outdated. Close it and request a fresh quote." />}
      <div className="actions">
        <button className="button secondary" disabled={busy} onClick={() => setPreview(null)}>Back to cart</button>
        <button className="button accent" disabled={busy || stale || expired} onClick={() => void approve()}>
          {busy ? "Submitting…" : stage === "budget" ? "Approve budget overage" : stage === "high" ? "Confirm high-value order" :
            preview.requires_budget_override ? "Continue to budget approval" : "Confirm order · " + inr(preview.total_paise)}</button>
      </div>
    </Modal>}
    {busy && !preview && <p role="status">Getting your latest quote…</p>}
  </div>;
}

export function CheckoutPage() { return <Protected><ManualCheckout /></Protected>; }
