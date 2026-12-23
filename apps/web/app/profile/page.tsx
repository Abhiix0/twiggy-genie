import Link from "next/link";
import { Placeholder } from "../../components/placeholder";

export const metadata = { title: "Profile" };

export default function ProfilePage() {
  return (
    <Placeholder title="Profile">
      <nav className="utility-nav" aria-label="Account route previews">
        <Link href="/login">Log in</Link>
        <Link href="/signup">Sign up</Link>
        <Link href="/onboarding">Onboarding</Link>
        <Link href="/settings/connect">Connect MCP</Link>
      </nav>
    </Placeholder>
  );
}
