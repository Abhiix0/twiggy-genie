"use client";

import { ArrowRight, CircleUserRound, LogOut, MapPin, Plug, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, errorText, sessionAction } from "../lib/api";
import { allergenLabels, cities, diets, type Allergen, type Profile } from "../lib/commerce";
import { useSession } from "./session";
import { ActionLink, GenieArt, Notice, Pending, Protected } from "./ui";

export function AuthPage({ signup = false, verificationFailed = false }: { signup?: boolean; verificationFailed?: boolean }) {
  const { phase, configured, reloadSession, issue } = useSession();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(verificationFailed ? "Verification could not be completed. Try signing in again." : "");
  const [checkEmail, setCheckEmail] = useState(false);
  useEffect(() => {
    if (phase === "ready") router.replace("/");
    if (phase === "onboarding") router.replace("/onboarding");
  }, [phase, router]);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true); setProblem("");
    try {
      const result = await sessionAction(signup ? "signup" : "login", {
        email: String(data.get("email")), password: String(data.get("password")),
      });
      if (result.signedIn) {
        const next = await reloadSession();
        if (next !== "ready" && next !== "onboarding") setProblem("Sign-in could not restore your session. Please try again.");
      } else setCheckEmail(true);
    } catch (error) { setProblem(errorText(error)); }
    finally { setBusy(false); }
  };
  if (phase === "loading") return <Pending label="Checking session" />;
  return <section className="auth-layout">
    <div className="auth-visual"><GenieArt size={270} /><h1>Your wish, my dish.</h1><p>Find something you’ll love, with your preferences in mind.</p></div>
    <div className="panel auth-panel">
      <div className="icon-tile"><CircleUserRound /></div>
      <h2>{signup ? "Create your account" : "Welcome back"}</h2>
      <p>{signup ? "Set up your food preferences after signing in." : "Sign in to plan your next meal."}</p>
      <Notice message={!configured ? "Sign-in is not configured for this installation." : issue || problem} />
      {checkEmail ? <div className="success-banner" role="status">Check your email for the verification link, then return to sign in.</div> :
        <form className="stack" onSubmit={(event) => void submit(event)}>
          <label>Email address<input type="email" name="email" autoComplete="email" maxLength={254} required /></label>
          <label>Password<input type="password" name="password" autoComplete={signup ? "new-password" : "current-password"} minLength={signup ? 6 : 1} maxLength={256} required /></label>
          <button className="button primary stretch" disabled={busy || !configured}>{busy ? "Please wait…" : signup ? "Create account" : "Sign in"}<ArrowRight size={18} /></button>
        </form>}
      <Link href={signup ? "/login" : "/signup"}>{signup ? "Already have an account? Sign in" : "New to Twiggy? Create an account"}</Link>
    </div>
  </section>;
}

function ProfileForm({ profile, onboarding }: { profile: Profile | null; onboarding: boolean }) {
  const router = useRouter();
  const { setProfile, logout, notify } = useSession();
  const [custom, setCustom] = useState(profile?.coordinate_source === "user_supplied");
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  const [conflict, setConflict] = useState(false);
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = {
      expected_version: profile?.version, city: form.get("city"), diet: form.get("diet"),
      allergens: form.getAll("allergens") as Allergen[], default_budget: Number(form.get("budget")),
      coordinate_source: custom ? "user_supplied" : "demo_city_center",
      ...(custom ? { address_text: form.get("address"), lat: Number(form.get("lat")), lng: Number(form.get("lng")) } : {}),
    };
    setWorking(true); setProblem(""); setConflict(false);
    try {
      setProfile(await api<Profile>("profile", { method: "PATCH", body }));
      notify("Food preferences saved.");
      if (onboarding) router.replace("/");
    } catch (error) {
      setConflict(error instanceof ApiError && error.code === "PROFILE_CART_CONFLICT");
      setProblem(errorText(error));
    } finally { setWorking(false); }
  };
  return <div className="profile-layout">
    <section className="panel form-panel">
      <div className="row"><div className="icon-tile"><ShieldCheck /></div><div><h1>{onboarding ? "Set up your food plan" : "Your food plan"}</h1><p>Choose how Twiggy finds meals for you.</p></div></div>
      <Notice message={problem} />
      {conflict && <p><Link href="/cart">Review and edit the items in your cart</Link>, then return to save.</p>}
      <form className="stack" onSubmit={(event) => void save(event)}>
        <div className="form-grid">
          <label>Delivery city<select name="city" defaultValue={profile?.city ?? "Bengaluru"}>
            {cities.map((city) => <option key={city}>{city}</option>)}</select></label>
          <label>Diet<select name="diet" defaultValue={profile?.diet ?? "veg"}>
            {Object.entries(diets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        </div>
        <fieldset><legend>Listed allergens to avoid</legend><div className="choice-grid">
          {Object.entries(allergenLabels).map(([key, label]) => <label key={key} className="check-option">
            <input type="checkbox" name="allergens" value={key} defaultChecked={profile?.allergens.includes(key as Allergen)} />{label}
          </label>)}
        </div><p className="help">Catalogue labels can’t guarantee absence of cross-contact.</p></fieldset>
        <label>Default order budget (₹)<input name="budget" type="number" min="0" max="1000000000" step="1" required defaultValue={(profile?.default_budget_paise ?? 50_000) / 100} /></label>
        <fieldset><legend>Delivery location</legend>
          <label className="check-option"><input type="radio" name="mode" checked={!custom} onChange={() => setCustom(false)} />Use simulated city centre</label>
          <label className="check-option"><input type="radio" name="mode" checked={custom} onChange={() => setCustom(true)} />Specify an address and coordinates</label>
          {custom ? <div className="stack compact-stack"><label>Delivery address<input name="address" maxLength={300} required defaultValue={profile?.coordinate_source === "user_supplied" ? profile.address_text : ""} /></label>
            <div className="form-grid"><label>Latitude<input name="lat" type="number" step="any" min={-90} max={90} required defaultValue={profile?.coordinate_source === "user_supplied" ? profile.lat : undefined} /></label>
              <label>Longitude<input name="lng" type="number" step="any" min={-180} max={180} required defaultValue={profile?.coordinate_source === "user_supplied" ? profile.lng : undefined} /></label></div></div> :
            <p className="help">Estimates use your city’s approximate centre for the food-ordering simulation.</p>}
        </fieldset>
        <button className="button primary" disabled={working}>{working ? "Saving…" : onboarding ? "Save and explore" : "Save preferences"}<ArrowRight size={18} /></button>
      </form>
    </section>
    <aside className="panel form-panel">
      <div className="icon-tile"><MapPin /></div><h2>{onboarding ? "Delivery simulation" : "Account and integrations"}</h2>
      <p>{profile ? profile.address_text : "Your location is used to estimate delivery times."}</p>
      <div className="stack compact-stack">
        {!onboarding && <Link href="/settings/connect" className="button secondary"><Plug size={17} />Connect an MCP client</Link>}
        <button className="button secondary" onClick={() => void logout().catch((error: unknown) => setProblem(errorText(error)))}><LogOut size={17} />Sign out</button>
      </div>
    </aside>
  </div>;
}

export function ProfilePage({ onboarding = false }: { onboarding?: boolean }) {
  const { profile, phase, reloadSession } = useSession();
  if (onboarding && phase === "ready") return <section className="panel empty"><h1>Your food plan is ready</h1><ActionLink href="/">Explore meals</ActionLink></section>;
  return <Protected onboarding={onboarding}>
    <ProfileForm key={profile?.version ?? "new"} profile={profile} onboarding={onboarding} />
    {phase === "error" && <button className="button secondary" onClick={() => void reloadSession()}>Reload profile</button>}
  </Protected>;
}
