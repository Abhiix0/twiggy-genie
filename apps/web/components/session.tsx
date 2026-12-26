"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, api, errorText, request, sessionAction } from "../lib/api";
import type { Cart, CartConstraints, Line, Profile } from "../lib/commerce";

type Phase = "loading" | "guest" | "onboarding" | "ready" | "error";
type CartChange =
  | { type: "add"; dishId: string; quantity?: number; constraints?: CartConstraints }
  | { type: "set"; dishId: string; quantity: number }
  | { type: "remove"; dishId: string }
  | { type: "clear" };
type SessionContext = {
  phase: Phase; profile: Profile | null; cart: Cart | null; cartError: string;
  issue: string; configured: boolean; pending: boolean; sheetOpen: boolean;
  sessionStep: string; hasSession: boolean;
  setSheetOpen: (open: boolean) => void; setProfile: (profile: Profile) => void;
  reloadSession: (signal?: AbortSignal) => Promise<Phase>; reloadCart: () => Promise<Cart | null>;
  acceptCart: (cart: Cart) => void; mutateCart: (change: CartChange) => Promise<Cart | null>;
  reorder: (items: Line[]) => Promise<void>;
  logout: () => Promise<void>; notify: (message: string) => void;
  draft: string; setDraft: (value: string) => void;
};
const Context = createContext<SessionContext | null>(null);

export function useSession() {
  const session = useContext(Context);
  if (!session) throw new Error("Twiggy session provider is missing.");
  return session;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>("loading");
  const [configured, setConfigured] = useState(true);
  const [profile, setProfileState] = useState<Profile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [cartError, setCartError] = useState("");
  const [issue, setIssue] = useState("");
  const [sessionStep, setSessionStep] = useState("Checking your session…");
  const [hasSession, setHasSession] = useState(false);
  const [pending, setPending] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState("");
  const generation = useRef(0);
  const latest = useRef<Cart | null>(null);
  const lock = useRef(false);
  const sessionFlight = useRef<{ controller: AbortController; signal: AbortSignal; result: Promise<Phase> } | null>(null);

  const acceptCart = useCallback((next: Cart) => {
    if (!latest.current || latest.current.cart_id !== next.cart_id || latest.current.version <= next.version) {
      latest.current = next;
      setCart(next);
    }
    setCartError("");
  }, []);

  const reloadCart = useCallback(async () => {
    const scope = generation.current;
    try {
      const next = await api<Cart>("cart");
      if (scope !== generation.current) return null;
      acceptCart(next);
      return next;
    } catch (error) {
      if (scope === generation.current) setCartError(errorText(error));
      return null;
    }
  }, [acceptCart]);

  const reset = useCallback(() => {
    generation.current += 1;
    latest.current = null;
    setCart(null);
    setCartError("");
    setProfileState(null);
    setSheetOpen(false);
    setDraft("");
  }, []);

  const reloadSession = useCallback((caller?: AbortSignal): Promise<Phase> => {
    if (sessionFlight.current && !sessionFlight.current.signal.aborted) return sessionFlight.current.result;
    const controller = new AbortController();
    const signal = caller ? AbortSignal.any([caller, controller.signal]) : controller.signal;
    reset();
    setIssue("");
    setPhase("loading");
    setSessionStep("Checking your session…");
    const scope = generation.current;
    const active = () => scope === generation.current && !signal.aborted;
    const result = (async (): Promise<Phase> => {
      let next: Phase = "guest";
      try {
        const response = await request("/api/session", { signal });
        const session = await response.json() as { configured: boolean; signedIn: boolean };
        if (!active()) return "guest";
        setConfigured(session.configured);
        setHasSession(session.signedIn);
        if (session.signedIn) {
          setSessionStep("Getting your food plan ready…");
          let plan: Profile;
          try {
            plan = await api<Profile>("profile", { signal });
          } catch (error) {
            if (!active() || !(error instanceof ApiError) || ![0, 502, 503, 504].includes(error.status) ||
              error.code === "BACKEND_NOT_CONFIGURED") throw error;
            setSessionStep("Waking up the kitchen…");
            await api<{ status: string }>("readiness", { signal });
            if (!active()) return "guest";
            setSessionStep("Almost ready!");
            plan = await api<Profile>("profile", { signal });
          }
          if (!active()) return "guest";
          setProfileState(plan);
          next = "ready";
          void reloadCart();
        }
      } catch (error) {
        if (!active()) return "guest";
        if (error instanceof ApiError && error.code === "PROFILE_REQUIRED") next = "onboarding";
        else if (error instanceof ApiError && error.status === 401) setHasSession(false);
        else {
          next = "error";
          setIssue(errorText(error));
        }
      }
      if (active()) setPhase(next);
      return next;
    })().finally(() => {
      if (sessionFlight.current?.controller === controller) sessionFlight.current = null;
      if (signal.aborted && scope === generation.current) {
        setPhase("error");
        setIssue("Session loading was interrupted. Try again to resume.");
      }
    });
    sessionFlight.current = { controller, signal, result };
    return result;
  }, [reloadCart, reset]);

  useEffect(() => {
    const controller = new AbortController();
    const id = window.setTimeout(() => void reloadSession(), 0);
    const expired = () => {
      sessionFlight.current?.controller.abort();
      reset();
      setHasSession(false);
      setPhase("guest");
      setNotice("Your session expired. Sign in to continue.");
      router.replace("/login");
    };
    window.addEventListener("twiggy-session-expired", expired, { signal: controller.signal });
    return () => { window.clearTimeout(id); controller.abort(); sessionFlight.current?.controller.abort(); };
  }, [reloadSession, reset, router]);

  useEffect(() => {
    if (!notice) return;
    const id = window.setTimeout(() => setNotice(""), 5000);
    return () => window.clearTimeout(id);
  }, [notice]);

  useEffect(() => {
    if (phase !== "ready") return;
    const abort = new AbortController();
    window.addEventListener("focus", () => {
      const scope = generation.current;
      void reloadCart();
      void api<Profile>("profile", { signal: abort.signal }).then((current) => {
        if (scope === generation.current && !abort.signal.aborted) {
          setProfileState((previous) => previous && previous.version >= current.version ? previous : current);
        }
      }).catch(() => undefined);
    }, { signal: abort.signal });
    return () => abort.abort();
  }, [phase, reloadCart]);

  const setProfile = (next: Profile) => {
    setProfileState(next);
    setPhase("ready");
    void reloadCart();
  };

  const mutateCart = async (change: CartChange) => {
    if (lock.current) throw new ApiError(409, "CART_BUSY", "Wait for the current cart change to finish.");
    lock.current = true;
    setPending(true);
    const scope = generation.current;
    try {
      const current = latest.current ?? await reloadCart();
      if (!current || scope !== generation.current) {
        throw new ApiError(409, "CART_UNAVAILABLE", "Refresh your cart before changing it.");
      }
      const expected_version = current.version;
      let next: Cart;
      if (change.type === "add") next = await api<Cart>("cart/items", {
        method: "POST", body: { ...change.constraints, dish_id: change.dishId, quantity: change.quantity ?? 1, expected_version },
      });
      else if (change.type === "set") next = await api<Cart>("cart/items/" + encodeURIComponent(change.dishId), {
        method: "PATCH", body: { quantity: change.quantity, expected_version },
      });
      else next = await api<Cart>((change.type === "clear" ? "cart" : "cart/items/" + encodeURIComponent(change.dishId))
        + "?expected_version=" + expected_version, { method: "DELETE" });
      if (scope === generation.current) acceptCart(next);
      return next;
    } catch (error) {
      if (error instanceof ApiError && (error.code.includes("VERSION") || !error.status || error.status === 503)) {
        await reloadCart();
      }
      throw error;
    } finally {
      lock.current = false;
      setPending(false);
    }
  };

  const logout = async () => {
    await sessionAction("logout");
    sessionFlight.current?.controller.abort();
    setHasSession(false);
    reset();
    setPhase("loading");
    window.location.replace("/login");
  };

  const reorder = async (items: Line[]) => {
    if (lock.current) throw new ApiError(409, "CART_BUSY", "Wait for the current cart change to finish.");
    lock.current = true;
    setPending(true);
    const scope = generation.current;
    let committed = 0;
    try {
      let current = await reloadCart();
      if (!current || scope !== generation.current) throw new ApiError(409, "CART_UNAVAILABLE", "Refresh your cart first.");
      if (current.items.length) throw new ApiError(409, "REORDER_CART_NOT_EMPTY", "Save or clear your current cart before reordering.");
      for (const item of items) {
        if (scope !== generation.current) return;
        current = await api<Cart>("cart/items", { method: "POST", body: {
          dish_id: item.dish_id, quantity: item.quantity, expected_version: current.version,
        } });
        committed += 1;
        if (scope === generation.current) acceptCart(current);
      }
    } catch (error) {
      if (scope === generation.current) await reloadCart();
      if (committed) throw new ApiError(409, "REORDER_INCOMPLETE", "Only some dishes were added. Review your cart. " + errorText(error));
      throw error;
    } finally {
      lock.current = false;
      setPending(false);
    }
  };

  return <Context.Provider value={{ phase, profile, cart, cartError, issue, configured, pending, sheetOpen, sessionStep, hasSession,
    setSheetOpen, setProfile, reloadSession, reloadCart, acceptCart, mutateCart, reorder, logout, notify: setNotice, draft, setDraft }}>
    {children}
    {notice && <div className="toast" role="status">{notice}<button className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice("")}>×</button></div>}
  </Context.Provider>;
}
