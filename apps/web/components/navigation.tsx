"use client";

import { ClipboardList, Home, MapPin, ShoppingBag, Sparkles, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { inr } from "../lib/commerce";
import { CartPanel } from "./cart-panel";
import { useSession } from "./session";
import { Modal } from "./ui";

const links = [
  { label: "Home", href: "/", icon: Home },
  { label: "Genie", href: "/genie", icon: Sparkles },
  { label: "Orders", href: "/orders", icon: ClipboardList },
  { label: "Profile", href: "/profile", icon: UserRound },
];

export function Navigation() {
  const pathname = usePathname();
  const { phase, profile, cart, sheetOpen, setSheetOpen } = useSession();
  const units = cart?.items.reduce((sum, line) => sum + line.quantity, 0) ?? 0;
  return <>
    <header className="shell-header">
      <Link href="/" className="wordmark" aria-label="Twiggy Genie home">twiggy<span>.</span><small>Genie <Sparkles size={13} /></small></Link>
      <nav className="primary-nav" aria-label="Main navigation">
        {links.map(({ label, href, icon: Icon }) => <Link key={href} href={href} aria-current={
          (href === "/" ? pathname === "/" || pathname.startsWith("/restaurants/") : pathname.startsWith(href)) ? "page" : undefined
        }><Icon size={19} />{label}</Link>)}
      </nav>
      <div className="header-actions">
        {profile && <Link href="/profile" className="location"><MapPin size={17} />{profile.city}</Link>}
        {phase === "ready" ? <button className="button accent cart-trigger" onClick={() => setSheetOpen(true)}
          aria-label={"Open cart, " + units + " items"}><ShoppingBag size={18} /><span>Cart</span>{units > 0 && <b>{units}</b>}</button> :
          phase === "guest" && <Link className="button accent small" href="/login">Sign in</Link>}
      </div>
    </header>
    {phase === "ready" && units > 0 && pathname !== "/cart" && pathname !== "/genie" && (
      <button className="mobile-cart-bar" onClick={() => setSheetOpen(true)}>
        <ShoppingBag size={21} /><span>{units} {units === 1 ? "item" : "items"} · {inr(cart!.total_paise)}</span><strong>View cart</strong>
      </button>
    )}
    {sheetOpen && <Modal title="Cart" close={() => setSheetOpen(false)} sheet><CartPanel mode="sheet" /></Modal>}
  </>;
}
