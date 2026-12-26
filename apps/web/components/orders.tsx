"use client";

import { Check, Clock3, MapPin, ShoppingBag, Truck, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import { api, errorText } from "../lib/api";
import { clockTime, inr, lifecycle, minutes, statusText, type Order, type Page } from "../lib/commerce";
import { ScreenTitle } from "./discovery";
import { useSession } from "./session";
import { dishImage } from "../lib/catalogue-images";
import { ActionLink, CatalogueImage, Modal, Notice, PanelEmpty, Pending, Protected } from "./ui";

export function Timeline({ order }: { order: Pick<Order, "status" | "events"> }) {
  return <ol className="timeline" aria-label="Order lifecycle">
    {lifecycle.map((status) => {
      const entry = order.events.find((event) => event.status === status);
      const current = order.status === status;
      return <li key={status} className={current ? "current" : entry ? "complete" : ""} aria-current={current ? "step" : undefined}>
        <span className="timeline-dot">{entry && !current && <Check size={13} />}</span>
        <strong>{statusText[status]}</strong>{entry && <time dateTime={entry.at}>{clockTime(entry.at)}</time>}
      </li>;
    })}
    {order.status === "CANCELLED" && <li className="cancelled"><span className="timeline-dot"><X size={13} /></span><strong>Order cancelled</strong></li>}
  </ol>;
}

function History() {
  const [orders, setOrders] = useState<Page<Order> | null>(null);
  const [error, setError] = useState("");
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void api<Page<Order>>("orders?limit=12&offset=" + offset, { signal: controller.signal }).then((result) => {
      setOrders(result); setError("");
    }).catch((error: unknown) => { if (!controller.signal.aborted) setError(errorText(error)); });
    return () => controller.abort();
  }, [offset, retry]);
  return <>
    <ScreenTitle title="Your orders">Track current orders and revisit earlier meals.</ScreenTitle>
    <Notice message={error} retry={() => setRetry((value) => value + 1)} />
    {!orders && !error && <Pending label="Loading orders" />}
    {orders?.items.length === 0 && <PanelEmpty title="No orders yet"><p>Your orders and delivery updates will appear here.</p><ActionLink href="/" accent>Discover your next meal</ActionLink></PanelEmpty>}
    <div className="order-grid">{orders?.items.map((order) => <article className="panel order-card" key={order.order_id}>
      <div className="row between">{order.items[0] ? <CatalogueImage src={dishImage(order.items[0].dish_id)} alt="" className="line-thumb" sizes="56px" /> :
        <span className="icon-tile"><ShoppingBag size={20} /></span>}<span className={order.status === "CANCELLED" ? "chip warn" : "chip purple-chip"}>{statusText[order.status]}</span></div>
      <h2>{order.restaurant_name}</h2><p>{order.items.map((line) => line.quantity + " × " + line.name).join(", ")}</p>
      <div className="row between"><strong>{inr(order.total_paise)}</strong><ActionLink href={"/orders/" + order.order_id}>View order</ActionLink></div>
    </article>)}</div>
    {orders && (offset > 0 || orders.has_more) && <div className="pagination"><button className="button secondary small" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</button><button className="button secondary small" disabled={!orders.has_more} onClick={() => setOffset(offset + 12)}>Next</button></div>}
  </>;
}

function ReorderAction({ order }: { order: Order }) {
  const { reorder, pending } = useSession();
  const router = useRouter();
  const [repeat, setRepeat] = useState(false);
  const [error, setError] = useState("");
  const add = async () => {
    setError("");
    try {
      await reorder(order.items);
      setRepeat(false);
      router.push("/cart");
    } catch (failure) { setError(errorText(failure)); }
  };
  return <><button className="button secondary" disabled={pending} onClick={() => { setError(""); setRepeat(true); }}>Reorder</button>
    {repeat && <Modal title="Reorder these dishes?" close={() => { if (!pending) setRepeat(false); }}>
      <p>Use an empty cart. Each dish is checked against today’s price, availability and your food preferences before it is added.</p>
      <ul className="quote-lines">{order.items.map((line) => <li key={line.dish_id} className="row">
        <CatalogueImage src={dishImage(line.dish_id)} alt="" className="line-thumb" sizes="48px" />{line.quantity} × {line.name}
      </li>)}</ul>
      <Notice message={error} />
      <div className="actions"><Link className="button secondary" href="/cart">Review current cart</Link>
        {!error && <button className="button accent" disabled={pending} onClick={() => void add()}>Add these dishes</button>}</div>
    </Modal>}</>;
}

export function RecentOrders() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void api<Page<Order>>("orders?limit=4", { signal: controller.signal }).then(({ items }) => {
      if (!controller.signal.aborted) setOrders(items);
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(errorText(failure));
    });
    return () => controller.abort();
  }, [retry]);
  return <section className="recent-orders stack" aria-labelledby="recent-orders-heading">
    <header className="row between"><h2 id="recent-orders-heading">Recent orders</h2><ActionLink href="/orders">View all orders</ActionLink></header>
    <Notice message={error} retry={() => { setError(""); setRetry((value) => value + 1); }} />
    {!orders && !error && <Pending label="Loading recent orders" />}
    {orders?.length === 0 && <PanelEmpty title="No orders yet"><ActionLink href="/" accent>Find a meal</ActionLink></PanelEmpty>}
    {orders?.map((order) => <article className="panel recent-order" key={order.order_id}>
      <CatalogueImage src={order.items[0] ? dishImage(order.items[0].dish_id) : null} alt="" className="line-thumb" sizes="64px" />
      <div className="recent-order-copy"><h3>{order.restaurant_name}</h3>
        <p>{order.items.map((line) => `${line.quantity} × ${line.name}`).join(", ")}</p>
        <div className="facts"><time dateTime={order.created_at}>{new Date(order.created_at).toLocaleDateString("en-IN", { dateStyle: "medium" })}</time>
          <span className={"chip " + (order.status === "CANCELLED" ? "warn" : "purple-chip")}>{statusText[order.status]}</span></div>
      </div>
      <div className="recent-order-actions"><strong>{inr(order.total_paise)}</strong>
        <div className="actions"><ActionLink href={`/orders/${order.order_id}`}>View order</ActionLink>
          {order.status !== "CANCELLED" && order.items.length > 0 && <ReorderAction order={order} />}</div></div>
    </article>)}
  </section>;
}

function Detail({ id }: { id: string }) {
  const { notify } = useSession();
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const latest = useRef<Order | null>(null);
  const cancellation = useRef(false);
  const path = "orders/" + encodeURIComponent(id);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let failures = 0;
    const poll = async () => {
      try {
        const value = await api<Order>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (latest.current?.status === "CANCELLED" && value.status !== "CANCELLED") return;
        latest.current = value;
        setOrder(value); setError(""); failures = 0;
        if (value.status === "CANCELLED" || value.status === "DELIVERED") return;
      } catch (failure) {
        if (controller.signal.aborted) return;
        setError(errorText(failure));
        failures += 1;
      }
      timer = window.setTimeout(() => void poll(), failures ? Math.min(30_000, 4000 * 2 ** failures) : document.hidden ? 15_000 : 4000);
    };
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, refresh]);
  const cancel = async () => {
    if (cancellation.current) return;
    cancellation.current = true; setBusy(true); setError("");
    try {
      const result = await api<Order>(path + "/cancel", { method: "POST" });
      latest.current = result; setOrder(result); notify("Order cancelled.");
    } catch (failure) { setError(errorText(failure)); }
    finally { setConfirm(false); setBusy(false); cancellation.current = false; setRefresh((value) => value + 1); }
  };
  return <>
    <ScreenTitle title={order?.restaurant_name ?? "Order tracking"}>Simulated delivery</ScreenTitle>
    <Link href="/orders" className="text-button">Back to orders</Link>
    <Notice message={error} retry={() => setRefresh((value) => value + 1)} />
    {!order && !error && <Pending label="Loading order" />}
    {order && <div className="two-columns tracking-layout">
      <section className="panel form-panel">
        <h2>Order summary</h2>
        <ul className="quote-lines">
          {order.items.map((line) => <li key={line.dish_id} className="row between"><span className="row"><CatalogueImage src={dishImage(line.dish_id)} alt="" className="line-thumb" sizes="48px" />{line.quantity} × {line.name}</span><strong>{inr(line.line_total_paise)}</strong></li>)}
        </ul>
        <div className="row between total"><span>Total</span><strong>{inr(order.total_paise)}</strong></div>
        {order.delivery_address && <p className="row"><MapPin size={17} />{order.delivery_address.address_text}</p>}
        <p className="row"><Clock3 size={17} />Placed at {clockTime(order.created_at)}</p>
        <div className="actions">
          {order.cancellable && <button className="button secondary" onClick={() => setConfirm(true)}>Cancel order</button>}
          <ReorderAction order={order} />
        </div>
      </section>
      <section className="panel tracking-panel">
        <div className="tracking-hero"><div><div className="row"><Truck size={23} /><h2>Order tracking</h2></div>
          <strong>{order.status === "DELIVERED" || order.status === "CANCELLED" ? statusText[order.status] : minutes(order.remaining_minutes)}</strong>
          {order.status !== "DELIVERED" && order.status !== "CANCELLED" && <p>{statusText[order.status]}</p>}</div>
          <Image className="delivery-scooter" src="/food/decor/delivery-scooter.webp" alt="" width={896} height={600} sizes="(max-width: 768px) 140px, 230px" /></div>
        <Timeline order={order} />
      </section>
    </div>}
    {confirm && <Modal title="Cancel this order?" close={() => { if (!busy) setConfirm(false); }}><p>Cancellation is available before preparation starts.</p>
      <div className="actions"><button className="button secondary" disabled={busy} onClick={() => setConfirm(false)}>Keep order</button><button className="button accent" disabled={busy} onClick={() => void cancel()}>Cancel order</button></div>
    </Modal>}
  </>;
}

export function OrdersPage({ id }: { id?: string }) {
  return <Protected>{id ? <Detail key={id} id={id} /> : <History />}</Protected>;
}
