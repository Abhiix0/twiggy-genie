"use client";

import { useEffect, useState } from "react";
import { api, errorText } from "../lib/api";
import type { MealPeriod, MealPicks } from "../lib/commerce";
import { useSession } from "./session";
import { DishCard, Notice, Pending } from "./ui";

const names: Record<MealPeriod, string> = {
  breakfast: "Breakfast picks", lunch: "Lunch picks", evening: "Evening snack ideas",
  dinner: "Dinner picks", late_night: "Late-night options",
};

export function MealSuggestions() {
  const { profile, cart } = useSession();
  const version = `${profile?.version ?? ""}/${cart?.version ?? ""}`;
  const [view, setView] = useState<{ version: string; value?: MealPicks; error?: string }>();
  const [favourites, setFavourites] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<MealPicks>("meal-recommendations", { signal: controller.signal }).then((value) => {
      if (!controller.signal.aborted) setView({ version, value });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setView({ version, error: errorText(error) });
    });
    return () => controller.abort();
  }, [version, retry]);
  if (view?.version !== version) return <Pending label="Loading meal picks" />;
  if (view.error) return <Notice message={view.error} retryLabel="Reload meal picks" retry={() => setRetry((value) => value + 1)} />;
  const picks = view.value;
  if (!picks) return null;
  const showFavourites = favourites && picks.favourites.length > 0;
  const items = showFavourites ? picks.favourites : picks.items;
  const title = showFavourites ? "Your favourites" : picks.matched_period ? names[picks.period] : "Meal picks";
  return <section className="meal-picks stack compact-stack" aria-label={title}>
    <div className="row"><h2>{title}</h2>{picks.favourites.length > 0 &&
      <button className="button secondary small" onClick={() => setFavourites(!showFavourites)}>
        {showFavourites ? "See meal picks" : "See your favourites"}
      </button>}</div>
    {items.length ? <ul className="meal-pick-strip" tabIndex={0} aria-label={title}>
      {items.map((dish) => <li key={dish.dish_id}><DishCard dish={dish} restaurant={dish.restaurant_name} /></li>)}
    </ul> : <p className="help">No meal picks match your current food plan.</p>}
  </section>;
}
