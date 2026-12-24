"use client";

import { AlertTriangle, ArrowRight, Minus, Plus, ShoppingBag, Trash2, Wallet } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { errorText } from "../lib/api";
import { inr, minutes } from "../lib/commerce";
import { dishImage } from "../lib/catalogue-images";
import { useSession } from "./session";
import { CatalogueImage, Checks, Modal, Notice, Pending } from "./ui";

export function CartPanel({ mode = "sidebar", onReview }: { mode?: "sidebar" | "page" | "sheet"; onReview?: () => void }) {
  const { cart, pending, mutateCart, cartError, reloadCart, setSheetOpen } = useSession();
  const [message, setMessage] = useState("");
  const [clear, setClear] = useState(false);
  const edit = async (change: Parameters<typeof mutateCart>[0]) => {
    setMessage("");
    try { await mutateCart(change); setClear(false); }
    catch (error) { setMessage(errorText(error)); }
  };
  if (!cart) return cartError ? <Notice message={cartError} retry={() => void reloadCart()} /> : <Pending label="Loading cart" />;
  const units = cart.items.reduce((sum, item) => sum + item.quantity, 0);
  return <section className={"panel cart-panel " + (mode === "sidebar" ? "sticky-panel" : "")} aria-label="Current cart">
    <header className="row between"><h2 className="row"><ShoppingBag className="purple" /> Your cart</h2><span className="chip purple-chip">{units} {units === 1 ? "item" : "items"}</span></header>
    <Notice message={message || cartError} retry={cartError ? () => void reloadCart() : undefined} />
    {cart.items.length === 0 ? <div className="cart-empty"><p>Your cart is empty.</p><Link href="/" onClick={() => setSheetOpen(false)}>Explore nearby restaurants</Link></div> :
      <>
        <ul className="cart-lines">{cart.items.map(({ dish, quantity, line_total_paise }) => <li key={dish.dish_id} className="cart-line">
          <CatalogueImage src={dishImage(dish.dish_id)} alt="" sizes="64px" />
          <div className="cart-line-copy"><strong>{dish.name}</strong><div>{inr(line_total_paise)}</div>
            <div className="quantity">
              <button aria-label={"Decrease " + dish.name} disabled={pending} onClick={() => void edit(quantity === 1 ? { type: "remove", dishId: dish.dish_id } : { type: "set", dishId: dish.dish_id, quantity: quantity - 1 })}><Minus size={16} /></button>
              <span aria-label="Quantity">{quantity}</span>
              <button aria-label={"Increase " + dish.name} disabled={pending || quantity >= 50} onClick={() => void edit({ type: "set", dishId: dish.dish_id, quantity: quantity + 1 })}><Plus size={16} /></button>
            </div>
          </div>
          <button className="icon-button" disabled={pending} aria-label={"Remove " + dish.name} onClick={() => void edit({ type: "remove", dishId: dish.dish_id })}><Trash2 size={17} /></button>
        </li>)}</ul>
        <p className="help">Food photos are illustrative.</p>
        <div className={"budget-box" + (cart.budget_remaining_paise < 0 ? " over-budget" : "")}><div className="row"><Wallet size={19} />{cart.budget_remaining_paise < 0 ? "Over budget" : "Budget remaining"}</div>
          <strong>{inr(Math.abs(cart.budget_remaining_paise))}</strong>
          <small>{cart.request_budget_paise == null ? "Default budget" : "Request cap"} {inr(cart.request_budget_paise ?? cart.default_budget_paise)}</small></div>
        {cart.requires_budget_override && <div className="check warn" role="status"><AlertTriangle size={18} />
          <span>Above your default budget by <strong>{inr(cart.total_paise - cart.default_budget_paise)}</strong>. Separate approval is required at checkout.</span>
        </div>}
        {(mode === "page" || cart.requires_budget_override || cart.checks.some((check) => !check.passed)) &&
          <Checks checks={cart.checks} explicit={cart.active_constraints?.max_total_paise != null || cart.active_constraints?.max_eta_minutes != null} />}
        <div className="row between total"><span>Total <small>{minutes(cart.eta_minutes)}</small></span><strong>{inr(cart.total_paise)}</strong></div>
        <div className="actions">
          {onReview ? <button className="button accent stretch" disabled={pending} onClick={onReview}>Review order <ArrowRight size={18} /></button> :
            <Link className="button accent stretch" href="/cart" onClick={() => setSheetOpen(false)}>Review order <ArrowRight size={18} /></Link>}
          <button className="text-button" onClick={() => setClear(true)} disabled={pending}>Clear cart</button>
        </div>
      </>}
    {clear && <Modal title="Clear your cart?" close={() => setClear(false)}><p>Remove all items and reset the cart’s request constraints.</p>
      <div className="actions"><button className="button secondary" onClick={() => setClear(false)}>Keep items</button><button className="button accent" disabled={pending} onClick={() => void edit({ type: "clear" })}>Clear items</button></div></Modal>}
  </section>;
}
