import { ConnectPage } from "../../../components/connect";
import { mcpEndpoint } from "../../../lib/backend";
export const dynamic = "force-dynamic";
export default function Page() {
  let endpoint: string | null = null;
  try { endpoint = mcpEndpoint(process.env.TWIGGY_PUBLIC_MCP_URL, process.env.TWIGGY_BACKEND_ORIGIN); }
  catch { /* Render a configuration error without forwarding the supplied value. */ }
  return <ConnectPage endpoint={endpoint} />;
}
