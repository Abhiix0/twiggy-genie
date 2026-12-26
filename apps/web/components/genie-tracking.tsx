"use client";

import { CalendarClock } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, errorText, request } from "../lib/api";
import { dishImage } from "../lib/catalogue-images";
import { inr, minutes, statusText, type Tracking } from "../lib/commerce";
import { readOrderStream } from "../lib/stream";
import { Timeline } from "./orders";
import { CatalogueImage, Notice, Pending } from "./ui";

const terminal = (order: Tracking | null) => order?.status === "DELIVERED" || order?.status === "CANCELLED";

function waitForRetry(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    if (signal.aborted) { resolve(); return; }
    const settle = () => { window.clearTimeout(timer); signal.removeEventListener("abort", settle); resolve(); };
    const timer = window.setTimeout(settle, 1800);
    signal.addEventListener("abort", settle, { once: true });
  });
}

export function GenieTracking({ id, seed }: { id: string; seed: Tracking | null }) {
  const [order, setOrder] = useState(seed);
  const [problem, setProblem] = useState("");
  const [retry, setRetry] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const current = useRef(seed);
  const scope = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    scope.current = controller;
    const signal = controller.signal;
    const update = (next: Tracking) => {
      if (signal.aborted || terminal(current.current)) return true;
      current.current = next;
      setOrder(next);
      setProblem("");
      return terminal(next);
    };
    const follow = async () => {
      let failures = 0;
      while (!signal.aborted && !terminal(current.current)) {
        try {
          let received = false;
          const response = await request(`/api/commerce/orders/${id}/events`, { signal });
          await readOrderStream(response, id, (next) => {
            received = true;
            return update(next);
          });
          if (!received && !signal.aborted) throw new Error("No tracking snapshot");
          failures = 0;
        } catch (error) {
          if (signal.aborted) return;
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
            setProblem(errorText(error));
            return;
          }
          failures += 1;
          try { update(await api<Tracking>(`orders/${id}`, { signal })); }
          catch { if (signal.aborted) return; }
          if (terminal(current.current)) return;
          setProblem(failures >= 3 ? "Live updates paused. Refresh tracking to reconnect." : "Reconnecting to live order updates…");
          if (failures >= 3) return;
        }
        if (!terminal(current.current)) await waitForRetry(signal);
      }
    };
    void follow();
    return () => { controller.abort(); scope.current = null; };
  }, [id, retry]);

  const cancel = async () => {
    const signal = scope.current?.signal;
    if (!signal || signal.aborted || cancelling) return;
    setCancelling(true);
    try {
      const cancelled = await api<Tracking>(`orders/${id}/cancel`, { method: "POST", signal });
      if (signal.aborted) return;
      current.current = cancelled;
      setOrder(cancelled);
      setConfirm(false);
      setProblem("");
      setRetry((value) => value + 1);
    } catch (error) {
      if (!signal.aborted) { setConfirm(false); setProblem(errorText(error)); }
    } finally { if (!signal.aborted) setCancelling(false); }
  };

  return <section className="panel inline-tracking" aria-label="Live order tracking">
    {order ? <>
      <div className="row tracking-title">
        {order.items[0] && <CatalogueImage src={dishImage(order.items[0].dish_id)} alt="" sizes="56px" />}
        <div><h2>{order.restaurant_name}</h2><p>{order.items.map((line) => `${line.quantity} × ${line.name}`).join(", ")}</p></div>
        <strong>{inr(order.total_paise)}</strong>
      </div>
      <p role="status" className="tracking-current"><strong>{statusText[order.status]}</strong>
        {!terminal(order) && <span>Simulated ETA · {minutes(order.remaining_minutes)}</span>}</p>
      <Timeline order={order} />
      <div className="actions">
        <Link className="button secondary small" href={`/orders/${id}`}><CalendarClock size={16} /> Track order</Link>
        {order.cancellable && !confirm && <button className="text-button" onClick={() => setConfirm(true)}>Cancel order</button>}
        {order.cancellable && confirm && <><button className="text-button" disabled={cancelling} onClick={() => setConfirm(false)}>Keep order</button>
          <button className="button accent small" disabled={cancelling} onClick={() => void cancel()}>Confirm cancellation</button></>}
      </div>
    </> : !problem && <Pending label="Loading tracking" />}
    <Notice message={problem} retryLabel="Refresh tracking" retry={() => setRetry((value) => value + 1)} />
  </section>;
}
