import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "@fontsource/fredoka/latin-600.css";
import "@fontsource/plus-jakarta-sans/latin-400.css";
import "@fontsource/plus-jakarta-sans/latin-700.css";
import { Navigation } from "../components/navigation";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Twiggy Genie", template: "%s · Twiggy Genie" },
  description: "Twiggy Genie P00 foundation and route preview.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#main">Skip to content</a>
        <header className="shell-header">
          <Link href="/" className="wordmark">twiggy<span aria-hidden="true">.</span> genie</Link>
          <Navigation />
        </header>
        <main id="main" className="shell-main">{children}</main>
      </body>
    </html>
  );
}
