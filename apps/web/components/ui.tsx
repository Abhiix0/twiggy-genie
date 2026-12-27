"use client";

import { ArrowRight, Clock3, Leaf, Plus, ShieldCheck, ShoppingBag, Sparkles, Star, Utensils, X } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, errorText } from "../lib/api";
import { allergenLabels, inr, minutes, type CartConstraints, type Dish } from "../lib/commerce";
import { dishImage } from "../lib/catalogue-images";
import { useSession } from "./session";

export function GenieArt({ size = 160 }: { size?: number }) {
  return <Image className="genie-art" src="/illustrations/genie.webp" width={size} height={size} alt="" priority={size > 200} />;
}

export function Pending({ label = "Loading" }: { label?: string }) {
  return <div className="skeleton-grid" role="status" aria-label={label}>{[1, 2, 3].map((i) => <div key={i} className="skeleton" />)}</div>;
}

export function KitchenLoading({ message, retry }: { message: string; retry?: () => void }) {
  return <section className="kitchen-loading">
    <div className="kitchen-mascot" aria-hidden="true"><GenieArt size={180} /><Sparkles size={26} /><Sparkles size={15} /></div>
    <h2 role={retry ? "alert" : "status"}>{message}</h2>
    {retry && <button className="button secondary" onClick={retry}>Try again</button>}
  </section>;
}

export function PanelEmpty({ title, children, art }: { title: string; children?: ReactNode; art?: ReactNode }) {
  return <section className="panel empty">{art ?? <div className="icon-tile"><ShoppingBag size={22} /></div>}<h2>{title}</h2>{children}</section>;
}

export function Notice({ message, retry, retryLabel = "Try again" }: { message: string; retry?: () => void; retryLabel?: string }) {
  if (!message) return null;
  return <div className="notice" role="alert"><span>{message}</span>{retry && <button className="text-button" onClick={retry}>{retryLabel}</button>}</div>;
}

export function Protected({ children, onboarding = false }: { children: ReactNode; onboarding?: boolean }) {
  const { phase, issue, reloadSession, sessionStep, hasSession } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (phase === "guest") router.replace("/login");
    else if (phase === "onboarding" && !onboarding) router.replace("/onboarding");
  }, [phase, onboarding, router]);
  if (phase === "error") return hasSession ? <KitchenLoading message={issue} retry={() => void reloadSession()} /> :
    <Notice message={issue} retry={() => void reloadSession()} />;
  if (phase === "loading" && hasSession) return <KitchenLoading message={sessionStep} />;
  if (phase !== "ready" && !(phase === "onboarding" && onboarding)) return <Pending />;
  return children;
}

export function Modal({ title, children, close, sheet = false }: { title: string; children: ReactNode; close: () => void; sheet?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return <dialog ref={ref} aria-label={title} className={sheet ? "modal sheet" : "modal"}
    onCancel={(event) => { event.preventDefault(); close(); }}
    onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div className="modal-body">
      <header className="row between"><h2>{title}</h2><button className="icon-button" aria-label={"Close " + title} onClick={close}><X size={20} /></button></header>
      {children}
    </div>
  </dialog>;
}

export function CatalogueImage({ src, alt, className = "", sizes = "(max-width: 768px) 50vw, 320px", eager = false }: {
  src: string | null; alt: string; className?: string; sizes?: string; eager?: boolean;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const available = src && failed !== src;
  return <div className={"food-image " + className} data-artwork={available ? src : undefined}>
    {available ? <Image src={src} alt={alt} fill sizes={sizes} loading={eager ? "eager" : "lazy"} onError={() => setFailed(src)} /> :
      <Utensils aria-hidden="true" size={22} />}
  </div>;
}

export function Dietary({ dish }: { dish: Pick<Dish, "veg_type" | "jain_friendly" | "allergens" | "spice_level"> }) {
  const values = dish.allergens.map((value) => allergenLabels[value]).join(", ");
  return <div className="chips"><span className={"chip " + (dish.veg_type === "veg" ? "good" : "muted-chip")}><Leaf size={13} />
    {dish.veg_type === "veg" ? "Vegetarian" : dish.veg_type === "egg" ? "Contains egg" : "Non-vegetarian"}</span>
    {dish.jain_friendly && <span className="chip good">Jain-friendly</span>}
    <span className="chip">Spice {dish.spice_level}/5</span>
    <span className="chip">{values ? "Listed: " + values : "No listed allergens"}</span>
  </div>;
}

export function AddDish({ dish, constraints, disabled, quantity, onAdd }: { dish: Pick<Dish, "available" | "constraint_match" | "name" | "dish_id">; constraints?: CartConstraints; disabled?: boolean; quantity?: number; onAdd?: () => void }) {
  const { mutateCart, notify, pending } = useSession();
  const [problem, setProblem] = useState("");
  const [conflict, setConflict] = useState(false);
  const add = async () => {
    setProblem("");
    try {
      await mutateCart({ type: "add", dishId: dish.dish_id, constraints, quantity });
      notify("Added " + dish.name + " to your cart.");
    } catch (error) {
      if (error instanceof ApiError && error.code.includes("RESTAURANT_CONFLICT")) setConflict(true);
      else setProblem(errorText(error));
    }
  };
  const clear = async () => {
    try {
      await mutateCart({ type: "clear" });
      setConflict(false);
      notify("Cart cleared. Select Add to choose this dish.");
    } catch (error) { setProblem(errorText(error)); }
  };
  return <>
    <button className="button accent small" disabled={disabled || pending || !dish.available || dish.constraint_match === false}
      aria-label={"Add " + dish.name} onClick={onAdd ?? (() => void add())}>
      {dish.available && dish.constraint_match !== false ? <><Plus size={16} /> Add</> : "Unavailable"}
    </button>
    {!conflict && <Notice message={problem} />}
    {conflict && <Modal title="Switch restaurants?" close={() => setConflict(false)}>
      <p>Your cart has dishes from another restaurant. Clear it before adding this dish.</p>
      <Notice message={problem} />
      <div className="actions"><button className="button secondary" onClick={() => setConflict(false)}>Keep cart</button>
        <button className="button accent" disabled={pending} onClick={() => void clear()}>Clear current cart</button></div>
    </Modal>}
  </>;
}

export function DishCard({ dish, restaurant, constraints, disabled, quantity, onAdd }: { dish: Dish; restaurant?: string; constraints?: CartConstraints; disabled?: boolean; quantity?: number; onAdd?: () => void }) {
  return <article className="dish-card panel">
    <CatalogueImage src={dishImage(dish.dish_id)} alt={"Illustration of " + dish.name} />
    <div className="card-body">
      {restaurant && <div className="eyebrow">{restaurant}</div>}
      <h3>{dish.name}</h3>
      <div className="facts"><span><Clock3 size={15} />{minutes(dish.eta_minutes)}</span><span><Star size={15} className="star" />{dish.rating.toFixed(1)}</span></div>
      <Dietary dish={dish} />
      <div className="row between card-action"><strong>{inr(dish.price_paise)}</strong><AddDish dish={dish} constraints={constraints} disabled={disabled} quantity={quantity} onAdd={onAdd} /></div>
    </div>
  </article>;
}

export function ActionLink({ href, children, accent = false }: { href: string; children: ReactNode; accent?: boolean }) {
  return <Link href={href} className={"button " + (accent ? "accent" : "secondary")}>{children}<ArrowRight size={17} /></Link>;
}

export function Checks({ checks, explicit = false }: { checks: { code: string; passed: boolean; message: string }[]; explicit?: boolean }) {
  if (!checks.length) return null;
  const failures = checks.filter((check) => !check.passed);
  const passed = (code: string) => checks.some((check) => check.code === code && check.passed);
  return <div className="check-list">
    {passed("DIET_VIOLATION") && passed("ALLERGEN_CONFLICT") &&
      <span className="check good"><ShieldCheck size={16} />Diet and listed allergen checks passed.</span>}
    {explicit && passed("REQUEST_BUDGET_EXCEEDED") && passed("ETA_EXCEEDED") &&
      <span className="check good"><ShieldCheck size={16} />Explicit request limits satisfied.</span>}
    {failures.map(({ code, message }) => <span key={code} className="check warn"><ShieldCheck size={16} />{message}</span>)}
  </div>;
}
