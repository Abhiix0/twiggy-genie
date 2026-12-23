import type { ReactNode } from "react";

export function Placeholder({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <section className="placeholder">
      <h1>{title}</h1>
      <p>Structure only. This feature is scheduled for a later phase.</p>
      {children}
    </section>
  );
}
