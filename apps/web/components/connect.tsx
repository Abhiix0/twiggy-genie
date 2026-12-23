"use client";

import { Clipboard, KeyRound, Plug } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, errorText } from "../lib/api";
import { ScreenTitle } from "./discovery";
import { useSession } from "./session";
import { Notice, Protected } from "./ui";

const mandatory = ["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"];
type Issued = { token: string; token_id: string; expires_at: string };

export function ConnectPage({ endpoint }: { endpoint: string | null }) {
  const { notify } = useSession();
  const [issued, setIssued] = useState<Issued | null>(null);
  const [problem, setProblem] = useState("");
  const [working, setWorking] = useState(false);
  const config = JSON.stringify({ mcpServers: { twiggy: { type: "http", url: endpoint, headers: { Authorization: "Bearer <YOUR_USER_SCOPED_TOKEN>" } } } }, null, 2);
  const copy = async (value: string, success: string) => {
    try { await navigator.clipboard.writeText(value); notify(success); }
    catch { setProblem("Clipboard access is unavailable. Select and copy the value directly."); }
  };
  const issue = async () => {
    setWorking(true); setProblem("");
    try { setIssued(await api<Issued>("mcp/tokens", { method: "POST" })); }
    catch (error) { setProblem(errorText(error)); }
    finally { setWorking(false); }
  };
  const revoke = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const id = String(new FormData(event.currentTarget).get("token-id")).trim();
    setWorking(true); setProblem("");
    try {
      await api("mcp/tokens/" + encodeURIComponent(id), { method: "DELETE" });
      if (issued?.token_id === id) setIssued(null);
      notify("Integration token revoked.");
    } catch (error) { setProblem(errorText(error)); }
    finally { setWorking(false); }
  };
  return <Protected><ScreenTitle title="Connect to Twiggy MCP">Use Twiggy’s commerce tools from a compatible MCP client.</ScreenTitle>
    <Notice message={problem} />
    <div className="two-columns connect-layout">
      <section className="panel form-panel"><div className="icon-tile"><Plug /></div><h2>Streamable HTTP</h2>
        {endpoint ? <><p>Configured endpoint</p><code className="address-code">{endpoint}</code></> :
          <Notice message="The MCP endpoint needs an administrator to configure it." />}
        <p>Send a user-scoped token in the Authorization header. Keep it out of shared configuration.</p>
        {endpoint && <><pre>{config}</pre><button className="button secondary" onClick={() => void copy(config, "Placeholder configuration copied.")}><Clipboard size={17} /> Copy configuration</button></>}
        <h3>Available core tools</h3><ul className="tool-inventory">{mandatory.map((tool) => <li key={tool}><code>{tool}</code></li>)}</ul>
      </section>
      <section className="panel form-panel"><div className="icon-tile"><KeyRound /></div><h2>Integration tokens</h2>
        <p>Tokens are shown on issue. Save their IDs if you need to revoke them later.</p>
        <button className="button primary" disabled={working} onClick={() => void issue()}>Issue token</button>
        {issued && <div className="stack compact-stack"><label>Token<input value={issued.token} readOnly autoComplete="off" type="password" /></label>
          <label>Token ID<input value={issued.token_id} readOnly /></label>
          <small>Expires {new Date(issued.expires_at).toLocaleString("en-IN")}</small>
          <button className="button secondary" onClick={() => void copy(issued.token, "Integration token copied.")}>Copy token</button></div>}
        <form key={issued?.token_id ?? "fresh"} className="stack" onSubmit={(event) => void revoke(event)}>
          <label>Token ID to revoke<input name="token-id" type="text" placeholder="Token UUID" defaultValue={issued?.token_id} required
            pattern="[a-fA-F0-9\-]{36}" /></label><button className="button secondary" disabled={working}>Revoke token</button>
        </form>
      </section>
    </div>
  </Protected>;
}
