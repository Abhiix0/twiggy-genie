"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const links = [
  { label: "Home", href: "/" },
  { label: "Genie", href: "/genie" },
  { label: "Orders", href: "/orders" },
  { label: "Profile", href: "/profile" },
];

export function Navigation() {
  const pathname = usePathname();
  return (
    <nav className="primary-nav" aria-label="Main">
      {links.map(({ label, href }) => (
        <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}
