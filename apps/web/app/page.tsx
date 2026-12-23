import Link from "next/link";
import { backendIsHealthy } from "../lib/backend";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const healthy = await backendIsHealthy();
  return (
    <section className="home">
      <h1>Twiggy Genie</h1>
      <p>Phase P00 foundation preview. Explore the route shell.</p>
      <div className="foundation-status">
        <p><strong>Backend health</strong> {healthy ? "Reachable" : "Unavailable"}</p>
        <Link href="/genie">Open Genie placeholder</Link>
      </div>
    </section>
  );
}
