import { AuthPage } from "../../components/account";
export default async function Page({ searchParams }: { searchParams: Promise<{ verification?: string }> }) {
  return <AuthPage verificationFailed={(await searchParams).verification === "failed"} />;
}
