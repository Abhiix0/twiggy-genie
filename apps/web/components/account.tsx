"use client";

import { ArrowRight, CircleUserRound, LocateFixed, LogOut, MapPin, Plug, ShieldCheck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, api, errorText, sessionAction } from "../lib/api";
import { allergenLabels, cities, diets, type Allergen, type City, type Profile } from "../lib/commerce";
import { useSession } from "./session";
import { RecentOrders } from "./orders";
import { ActionLink, GenieArt, KitchenLoading, Notice, Protected } from "./ui";

export function AuthPage({ signup = false, verificationFailed = false }: { signup?: boolean; verificationFailed?: boolean }) {
  const { phase, configured, reloadSession, issue, sessionStep, hasSession } = useSession();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(verificationFailed ? "Verification could not be completed. Try signing in again." : "");
  const [checkEmail, setCheckEmail] = useState(false);
  const submitFlight = useRef<AbortController | null>(null);
  useEffect(() => () => submitFlight.current?.abort(), []);
  useEffect(() => {
    if (phase === "ready") router.replace("/");
    if (phase === "onboarding") router.replace("/onboarding");
  }, [phase, router]);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitFlight.current) return;
    const controller = new AbortController();
    submitFlight.current = controller;
    const data = new FormData(event.currentTarget);
    setBusy(true); setProblem("");
    try {
      const result = await sessionAction(signup ? "signup" : "login", {
        email: String(data.get("email")), password: String(data.get("password")),
      }, controller.signal);
      if (result.signedIn) {
        const next = await reloadSession(controller.signal);
        if (!controller.signal.aborted && next === "guest") setProblem("Sign-in could not restore your session. Please try again.");
      } else setCheckEmail(true);
    } catch (error) { if (!controller.signal.aborted) setProblem(errorText(error)); }
    finally { submitFlight.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  if (phase === "loading") return <KitchenLoading message={sessionStep} />;
  if (phase === "error" && hasSession) return <KitchenLoading message={issue} retry={() => void reloadSession()} />;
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
          <button className="button primary stretch" disabled={busy || !configured}>{busy ? (signup ? "Creating your account…" : "Signing you in…") : signup ? "Create account" : "Sign in"}<ArrowRight size={18} /></button>
        </form>}
      <Link href={signup ? "/login" : "/signup"}>{signup ? "Already have an account? Sign in" : "New to Twiggy? Create an account"}</Link>
    </div>
  </section>;
}

function ProfileForm({ profile, onboarding }: { profile: Profile | null; onboarding: boolean }) {
  const router = useRouter();
  const { setProfile, logout, notify } = useSession();
  const [city, setCity] = useState<City>(profile?.city ?? "Bengaluru");
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(() => profile?.coordinate_source === "user_supplied" ? { lat: profile.lat, lng: profile.lng } : null);
  const [locating, setLocating] = useState(false);
  const [locationStatus, setLocationStatus] = useState("");
  const locationRequest = useRef(0);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  const [conflict, setConflict] = useState(false);
  useEffect(() => () => { locationRequest.current += 1; }, []);

  const approximate = () => {
    locationRequest.current += 1;
    setLocating(false);
    setPin(null);
    setLocationStatus("");
  };

  const locate = () => {
    if (!navigator.geolocation) {
      setLocationStatus("Location is unavailable here. You can enter your address and use the city centre.");
      return;
    }
    const request = ++locationRequest.current;
    setLocating(true);
    setLocationStatus("Looking for your location…");
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (request !== locationRequest.current) return;
      setLocating(false);
      if (![coords.latitude, coords.longitude, coords.accuracy].every(Number.isFinite) ||
          Math.abs(coords.latitude) > 90 || Math.abs(coords.longitude) > 180 ||
          coords.accuracy < 0 || coords.accuracy > 1000) {
        setLocationStatus("Location is too imprecise. Try again or use the city centre for an approximate estimate.");
        return;
      }
      setPin({ lat: coords.latitude, lng: coords.longitude });
      setLocationStatus("Location found. Confirm your city and enter your delivery address before saving.");
    }, (error) => {
      if (request !== locationRequest.current) return;
      setLocating(false);
      const reason = error.code === 1 ? "Location permission was denied." :
        error.code === 3 ? "The location request timed out." : "Your location is unavailable.";
      setLocationStatus(reason + " You can still enter your address and use the city centre.");
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 8000 });
  };

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const address = String(form.get("address") ?? "").trim();
    if (pin && !address) { setProblem("Enter a delivery address to save the selected location."); return; }
    const body = {
      expected_version: profile?.version, city, diet: form.get("diet"),
      allergens: form.getAll("allergens") as Allergen[], default_budget: Number(form.get("budget")),
      coordinate_source: pin ? "user_supplied" : "demo_city_center",
      ...(address ? { address_text: address } : {}),
      ...pin,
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
  const savedAddress = profile?.coordinate_source === "demo_city_center" && profile.address_text === `${profile.city} city center (simulation)` ? "" : profile?.address_text;
  return <div className={onboarding ? "profile-layout onboarding-layout" : "profile-layout"}>
    <section className="panel form-panel">
      <div className="row"><div className="icon-tile"><ShieldCheck /></div><div><h1>{onboarding ? "Set up your food plan" : "Your food plan"}</h1><p>Choose how Twiggy finds meals for you.</p></div></div>
      <Notice message={problem} />
      {conflict && <p><Link href="/cart">Review and edit the items in your cart</Link>, then return to save.</p>}
      <form className="stack" onSubmit={(event) => void save(event)}>
        <fieldset className="delivery-fields" id="delivery-location" tabIndex={-1}><legend>Delivery location</legend>
          <div className="stack compact-stack">
            <div className="row location-choice"><button type="button" className="button secondary" disabled={working || locating} onClick={locate}><LocateFixed size={18} />Use my current location</button>
              <button type="button" className="text-button" disabled={working} onClick={approximate}>Use approximate city centre</button></div>
            <p className="help" role="status">{locationStatus || (pin ? "ETA uses your saved location. Check that the address matches it." : "Approximate ETA uses the selected city centre.")}</p>
            <label><span id="delivery-city-label">Delivery city</span><select name="city" aria-labelledby="delivery-city-label" value={city} onChange={(event) => {
              approximate(); setCity(event.target.value as City);
            }}>{cities.map((value) => <option key={value}>{value}</option>)}</select></label>
            <label>Delivery address<textarea name="address" autoComplete="street-address" maxLength={300}
              rows={2} required={Boolean(pin)} defaultValue={savedAddress ?? ""} placeholder="Flat or house number, street, landmark" /></label>
          </div>
        </fieldset>
        <div className="form-grid">
          <label><span id="profile-diet-label">Diet</span><select name="diet" aria-labelledby="profile-diet-label" required defaultValue={profile?.diet ?? ""}>
            <option value="" disabled>Choose your diet</option>
            {Object.entries(diets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <label>Default order budget (₹)<input name="budget" type="number" min="0" max="1000000000" step="1" required defaultValue={(profile?.default_budget_paise ?? 50_000) / 100} /></label>
        </div>
        <fieldset className="allergen-fields"><legend>Listed allergens to avoid</legend><div className="choice-grid">
          {Object.entries(allergenLabels).map(([key, label]) => <label key={key} className="check-option">
            <input type="checkbox" name="allergens" value={key} defaultChecked={profile?.allergens.includes(key as Allergen)} />{label}
          </label>)}
        </div><p className="help">Catalogue labels can’t guarantee absence of cross-contact.</p></fieldset>
        <button className={"button " + (onboarding ? "accent" : "primary")} disabled={working || locating}>{working ? "Saving…" : onboarding ? "Save and explore" : "Save preferences"}<ArrowRight size={18} /></button>
        {onboarding && <button type="button" className="text-button" onClick={() => void logout().catch((error: unknown) => setProblem(errorText(error)))}>Sign out</button>}
      </form>
    </section>
    <aside className={onboarding ? "onboarding-art" : "panel form-panel profile-account"}>
      {onboarding ? <><h2>Make Twiggy yours.</h2><p>Choose what you enjoy and what you need to avoid.</p>
        <Image src="/food/decor/veggie-friends.webp" alt="" width={896} height={600} sizes="(max-width: 768px) 110px, 400px" /></> :
        <><div className="icon-tile"><MapPin /></div><h2>Account and integrations</h2><p>{profile?.address_text}</p></>}
      {!onboarding && <div className="stack compact-stack">
        <Link href="/settings/connect" className="button secondary"><Plug size={17} />Connect an MCP client</Link>
        <button className="button secondary" onClick={() => void logout().catch((error: unknown) => setProblem(errorText(error)))}><LogOut size={17} />Sign out</button>
      </div>}
    </aside>
  </div>;
}

export function ProfilePage({ onboarding = false }: { onboarding?: boolean }) {
  const { profile, phase, reloadSession } = useSession();
  if (onboarding && phase === "ready") return <section className="panel empty"><h1>Your food plan is ready</h1><ActionLink href="/">Explore meals</ActionLink></section>;
  return <Protected onboarding={onboarding}>
    <ProfileForm key={profile?.version ?? "new"} profile={profile} onboarding={onboarding} />
    {!onboarding && <RecentOrders />}
    {phase === "error" && <button className="button secondary" onClick={() => void reloadSession()}>Reload profile</button>}
  </Protected>;
}
