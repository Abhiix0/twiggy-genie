"use client";

import { ArrowLeft, ArrowRight, Clock3, Filter, MapPin, Search, Sparkles, Star } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, errorText } from "../lib/api";
import { catalogueFilters, catalogueHref, catalogueOffset, catalogueQuery } from "../lib/catalogue-filters";
import { allergenLabels, cuisines, diets, inr, minutes, statusText, type Menu, type Order, type Page, type Restaurant } from "../lib/commerce";
import { CartPanel } from "./cart-panel";
import { MealSuggestions } from "./meal-picks";
import { useSession } from "./session";
import { cuisineImage, restaurantImages } from "../lib/catalogue-images";
import { ActionLink, CatalogueImage, DishCard, GenieArt, Notice, PanelEmpty, Pending, Protected } from "./ui";

const suggestions = ["Something spicy under ₹300", "Vegetarian and no peanuts", "Dinner within 30 minutes", "North Indian dinner"];

export function GenieHero({ guest = false }: { guest?: boolean }) {
  const router = useRouter();
  const { setDraft } = useSession();
  const [prompt, setPrompt] = useState("");
  const open = (value: string) => { setDraft(value); router.push("/genie"); };
  return <section className="hero">
    <div className="hero-copy">
      <h1>Meet <em>Genie</em><Sparkles size={29} aria-hidden="true" /></h1>
      <p>Tell me what you’re craving. I’ll find meals that fit your tastes, budget, and food preferences.</p>
      {guest ? <div className="actions"><Link className="button accent" href="/login">Sign in <ArrowRight size={18} /></Link>
        <Link className="button hero-secondary" href="/signup">Create an account</Link></div> :
        <form className="prompt" onSubmit={(event) => { event.preventDefault(); if (prompt.trim()) open(prompt.trim()); }}>
          <Sparkles aria-hidden="true" /><input aria-label="What are you craving?" placeholder="What are you craving?" value={prompt}
            maxLength={2000} onChange={(event) => setPrompt(event.target.value)} required />
          <button className="button accent round" aria-label="Ask Genie" disabled={!prompt.trim()}><ArrowRight size={22} /></button>
        </form>}
    </div>
    <div className="hero-art"><GenieArt size={340} /></div>
    {!guest && <div className="hero-suggestions" aria-label="Suggested Genie prompts">{suggestions.map((message) =>
      <button key={message} onClick={() => open(message)}>{message}</button>)}</div>}
  </section>;
}

export function FoodPlan() {
  const { profile } = useSession();
  if (!profile) return null;
  return <aside className="panel food-plan">
    <h2>Your food plan</h2>
    <dl><div><dt>Diet</dt><dd className="chip good">{diets[profile.diet]}</dd></div>
      <div><dt>Avoid</dt><dd>{profile.allergens.length ? profile.allergens.map((value) => allergenLabels[value]).join(", ") : "None selected"}</dd></div>
      <div><dt>Budget</dt><dd className="chip purple-chip">{inr(profile.default_budget_paise)} / order</dd></div></dl>
    <Link className="text-button" href="/profile">Edit preferences <ArrowRight size={15} /></Link>
  </aside>;
}

function ActiveOrder() {
  const [order, setOrder] = useState<Order | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void api<Page<Order>>("orders?limit=5", { signal: controller.signal }).then((result) =>
      setOrder(result.items.find((item) => item.status !== "DELIVERED" && item.status !== "CANCELLED") ?? null),
    ).catch(() => {});
    return () => controller.abort();
  }, []);
  if (!order) return null;
  return <aside className="panel active-order"><span className="chip purple-chip">Ongoing order</span><h2>{order.restaurant_name}</h2>
    <p>{statusText[order.status]} · {minutes(order.remaining_minutes)} left</p><ActionLink href={"/orders/" + order.order_id}>Track order</ActionLink></aside>;
}

const filterLabels: Record<string, string> = {
  query: "Search", diet: "Diet", max_price: "Maximum price", min_rating: "Restaurant rating",
  min_dish_rating: "Dish rating", max_eta_minutes: "Maximum ETA", spice: "Spice", exclude_allergens: "Avoid",
};

function FilterBar({ filters, apply, reset, menu = false }: {
  filters: URLSearchParams; apply: (values: URLSearchParams) => void; reset: () => void; menu?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const values = new URLSearchParams(filters);
    for (const key of Object.keys(filterLabels)) {
      if (menu && key === "min_rating") continue;
      values.delete(key);
    }
    for (const [key, value] of new FormData(event.currentTarget)) values.append(key, String(value));
    apply(values);
  };
  const active = [...filters].filter(([key]) => key !== "cuisine" && !(menu && key === "min_rating"));
  return <form className="panel filter-bar" onSubmit={submit}>
    <div className="row search-row">
      <label className="search-field"><Search size={19} /><input key={filters.get("query")} name="query" aria-label={menu ? "Search the menu" : "Search restaurants and dishes"}
        defaultValue={filters.get("query") ?? ""} placeholder={menu ? "Search the menu" : "Search restaurants or dishes"} maxLength={120} /></label>
      <button type="button" className="button secondary small" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}><Filter size={16} /> Filters</button>
      <button className="button primary small">Search</button>
    </div>
    <div key={filters.toString()} className="filter-fields" hidden={!expanded}>
      <label>Diet<select name="diet" defaultValue={filters.get("diet") ?? ""}><option value="">My profile</option>{Object.entries(diets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Maximum dish price (₹)<input name="max_price" defaultValue={filters.get("max_price") ?? ""} type="number" min="0" max="1000000000" step="1" /></label>
      {!menu && <label>Minimum restaurant rating<input name="min_rating" defaultValue={filters.get("min_rating") ?? ""} type="number" min="0" max="5" step="any" /></label>}
      <label>Minimum dish rating<input name="min_dish_rating" defaultValue={filters.get("min_dish_rating") ?? ""} type="number" min="0" max="5" step="any" /></label>
      <label>Maximum ETA (min)<input name="max_eta_minutes" defaultValue={filters.get("max_eta_minutes") ?? ""} type="number" min="0" max="100000" step="1" /></label>
      <label>Spice<select name="spice" defaultValue={filters.get("spice") ?? ""}><option value="">Any level</option><option value="mild">Mild (0–1)</option><option value="medium">Medium (2–3)</option><option value="spicy">Spicy (4–5)</option></select></label>
      <fieldset className="filter-allergens"><legend>Additional listed allergens to avoid</legend><div className="choice-grid">{Object.entries(allergenLabels).map(([key, label]) =>
        <label className="check-option" key={key}><input name="exclude_allergens" type="checkbox" value={key} defaultChecked={filters.getAll("exclude_allergens").includes(key)} />{label}</label>)}</div></fieldset>
      <button type="button" className="text-button" onClick={reset}>Reset filters</button>
    </div>
    {active.length > 0 && <div className="row filter-chips" aria-label="Active filters">{active.map(([key, value]) => {
      const shown = key === "diet" ? diets[value as keyof typeof diets] : key === "exclude_allergens" ? allergenLabels[value as keyof typeof allergenLabels] : value;
      return <button key={`${key}-${value}`} type="button" className="chip purple-chip" aria-label={`Clear ${filterLabels[key]} ${shown}`} onClick={() => {
        const next = new URLSearchParams(filters); next.delete(key, value); apply(next);
      }}>{filterLabels[key]} {shown} ×</button>;
    })}</div>}
  </form>;
}

function Browse({ restaurantId }: { restaurantId?: string }) {
  const router = useRouter();
  const { setDraft, profile } = useSession();
  const search = useSearchParams();
  const filters = catalogueFilters(new URLSearchParams(search.toString()));
  const cuisine = filters.get("cuisine") ?? "";
  const offset = catalogueOffset(search.get("offset"));
  const returnOffset = catalogueOffset(search.get("restaurantsOffset"));
  const [attempt, setAttempt] = useState(0);
  const [response, setResponse] = useState<{ key: string; result?: Page<Restaurant> | Menu; problem?: string }>();
  const limit = restaurantId ? 12 : 8;
  const path = restaurantId ? "restaurants/" + encodeURIComponent(restaurantId) + "/menu" : "restaurants";
  const endpoint = path + "?" + catalogueQuery(filters, Boolean(restaurantId), offset, limit);
  const requestKey = `${endpoint}|${profile?.version}|${attempt}`;
  const apply = (values: URLSearchParams, nextOffset = 0) => {
    const params = catalogueFilters(values);
    if (nextOffset) params.set("offset", String(nextOffset));
    if (restaurantId && returnOffset) params.set("restaurantsOffset", String(returnOffset));
    const next = catalogueHref(restaurantId ? `/restaurants/${restaurantId}` : "/", params);
    if (next !== window.location.pathname + window.location.search) window.history.pushState(null, "", next);
  };
  const reset = () => apply(new URLSearchParams());
  useEffect(() => {
    const controller = new AbortController();
    void api<Page<Restaurant> | Menu>(endpoint, { signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) setResponse({ key: requestKey, result });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setResponse({ key: requestKey, problem: errorText(error) });
    });
    return () => controller.abort();
  }, [endpoint, requestKey]);
  const current = response?.key === requestKey ? response : undefined;
  const { result, problem = "" } = current ?? {};
  const loading = !current;
  const menu = result && "restaurant" in result ? result : null;
  const restaurants = result && "items" in result ? result : null;
  const page = menu?.menu ?? restaurants;
  const retry = () => setAttempt((value) => value + 1);
  const menuFilters = new URLSearchParams(filters);
  if (offset) menuFilters.set("restaurantsOffset", String(offset));
  const backFilters = new URLSearchParams(filters);
  if (returnOffset) backFilters.set("offset", String(returnOffset));
  const selectCuisine = (value: string) => {
    const next = new URLSearchParams(filters);
    if (value && value !== cuisine) next.set("cuisine", value); else next.delete("cuisine");
    apply(next);
  };
  const pageControls = page && (offset > 0 || page.has_more) ? <div className="pagination">
    <button className="button secondary small" disabled={offset === 0} onClick={() => apply(filters, Math.max(0, offset - limit))}>Previous</button>
    <span>Page {Math.floor(offset / limit) + 1}</span><button className="button secondary small" disabled={!page.has_more} onClick={() => apply(filters, offset + limit)}>Next</button>
  </div> : null;
  return <div className={restaurantId ? "two-columns menu-layout" : "two-columns home-layout"}>
    <div className="stack browse-main">
      {!restaurantId && <GenieHero />}
      {restaurantId && menu && <div className="restaurant-hero">
        <CatalogueImage src={restaurantImages(menu.restaurant.restaurant_id).cover} alt={"Illustrative " + menu.restaurant.cuisine + " spread"}
          sizes="(max-width: 850px) 100vw, 1000px" eager />
        <div className="restaurant-copy">
          <Link className="button light small" href={catalogueHref("/", backFilters)}><ArrowLeft size={16} /> Restaurants</Link>
          <div className="restaurant-identity row"><CatalogueImage src={restaurantImages(menu.restaurant.restaurant_id).badge}
            alt="" className="restaurant-badge" sizes="64px" /><h1>{menu.restaurant.name}</h1></div>
          <div className="facts"><span>{menu.restaurant.cuisine}</span><span><Star size={17} className="star" />{menu.restaurant.rating.toFixed(1)}</span>
            <span><Clock3 size={17} />{minutes(menu.restaurant.min_eta_minutes)}</span><span className={"chip " + (menu.restaurant.is_open ? "good" : "warn")}>{menu.restaurant.is_open ? "Open" : "Closed"}</span></div>
          <button className="button hero-secondary small" onClick={() => {
            setDraft("Find a compatible meal at restaurant " + menu.restaurant.restaurant_id + " (" + menu.restaurant.name + ").");
            router.push("/genie");
          }}><Sparkles size={16} /> Ask Genie</button>
        </div>
      </div>}
      {!restaurantId && <section><div className="row between"><h2>Explore by cuisine</h2>
        {cuisine && <button className="text-button" onClick={() => selectCuisine("")}>Show all cuisines</button>}</div>
        <div className="cuisine-grid">{cuisines.map((value) => <button key={value} aria-pressed={cuisine === value} onClick={() => selectCuisine(value)}>
          <CatalogueImage src={cuisineImage(value)} alt="" className="cuisine-thumb" sizes="60px" />{value}</button>)}</div></section>}
      {!restaurantId && !cuisine && !filters.size && <MealSuggestions />}
      <FilterBar menu={Boolean(restaurantId)} filters={filters} apply={apply} reset={reset} />
      <section aria-busy={loading} className="stack">
        <div className="row between"><h2>{restaurantId ? "Menu" : cuisine || "Nearby restaurants"}</h2>
          {page && <span className="muted">{page.total_count} {restaurantId ? "dishes" : "restaurants"}</span>}</div>
        <Notice message={problem} retry={retry} />
        {loading && <><p role="status" className="sr-only">{restaurantId ? "Loading menu" : "Loading restaurants"}</p>
          <div className="card-grid catalogue-skeletons" aria-hidden="true">{[0, 1, 2].map((item) => <div key={item} className="panel catalogue-skeleton" />)}</div></>}
        {!loading && !problem && page?.items.length === 0 && <PanelEmpty title={restaurantId ? "No matching dishes" : "No matching restaurants"}>
          <p>{cuisine ? `No ${cuisine} results fit your filters in ${profile?.city}.` : "Try a different search or clear your optional filters."}</p>
          {filters.size > 0 && <button className="button secondary small" onClick={reset}>Clear all filters</button>}</PanelEmpty>}
        {!loading && menu && menu.menu.items.length > 0 && <div className="card-grid dishes">{menu.menu.items.map((dish) => <DishCard key={dish.dish_id} dish={dish} />)}</div>}
        {!loading && restaurants && restaurants.items.length > 0 && <div className="card-grid">{restaurants.items.map((restaurant) => <RestaurantCard key={restaurant.restaurant_id} restaurant={restaurant} search={menuFilters} />)}</div>}
        {pageControls}
      </section>
      {page && page.items.length > 0 && <p className="help">Illustrative food imagery. Delivery times are simulated.</p>}
    </div>
    <div className="stack browse-aside">
      {restaurantId && <CartPanel />}
      <FoodPlan />
      {!restaurantId && <ActiveOrder />}
    </div>
  </div>;
}

function RestaurantCard({ restaurant, search }: { restaurant: Restaurant; search: URLSearchParams }) {
  const art = restaurantImages(restaurant.restaurant_id);
  const href = catalogueHref("/restaurants/" + restaurant.restaurant_id, search);
  return <article className="panel restaurant-card">
    <CatalogueImage src={art.cover} alt={"Illustrative " + restaurant.cuisine + " spread"} /><div className="card-body">
      <div className="row between"><span className="eyebrow">{restaurant.cuisine}</span><span className="chip good">Open</span></div>
      <div className="restaurant-identity row"><CatalogueImage src={art.badge} alt="" className="restaurant-badge" sizes="40px" />
        <h3><Link href={href}>{restaurant.name}</Link></h3></div>
      <div className="facts"><span><Star size={15} className="star" />{restaurant.rating.toFixed(1)}</span><span><Clock3 size={15} />{minutes(restaurant.min_eta_minutes)}</span>
        <span><MapPin size={15} />{restaurant.distance_km.toFixed(1)} km</span></div>
      {restaurant.matching_dishes[0] && <p className="restaurant-dish">{restaurant.matching_dishes[0].name}</p>}
      <div className="row between card-action"><strong>{restaurant.min_price_paise == null ? "See menu" : "From " + inr(restaurant.min_price_paise)}</strong>
        <Link href={href} className="button secondary small" aria-label={"View menu for " + restaurant.name}>Menu <ArrowRight size={15} /></Link></div>
    </div>
  </article>;
}

export function HomePage() {
  const { phase, profile, issue, reloadSession } = useSession();
  if (phase === "guest") return <div className="guest-home"><GenieHero guest /></div>;
  if (phase === "error") return <Notice message={issue} retry={() => void reloadSession()} />;
  return <Protected><div className="welcome"><div><h2>What are you craving today?</h2><p>Discover good food in {profile?.city}.</p></div></div><Suspense fallback={<Pending label="Loading restaurants" />}><Browse /></Suspense></Protected>;
}

export function RestaurantPage({ id }: { id: string }) {
  return <Protected><Suspense fallback={<Pending label="Loading menu" />}><Browse restaurantId={id} /></Suspense></Protected>;
}

export function ScreenTitle({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="screen-title"><h1>{title}</h1>{children && <p>{children}</p>}</header>;
}
