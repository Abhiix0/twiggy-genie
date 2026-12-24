"use client";

import { ArrowLeft, ArrowRight, Clock3, Filter, MapPin, Search, Sparkles, Star } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, errorText, query } from "../lib/api";
import { allergenLabels, cuisines, diets, inr, minutes, statusText, type Menu, type Order, type Page, type Restaurant } from "../lib/commerce";
import { CartPanel } from "./cart-panel";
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

type Filters = { text: string; diet: string; price: string; rating: string; eta: string; spice: string };
const emptyFilters: Filters = { text: "", diet: "", price: "", rating: "", eta: "", spice: "" };

function FilterBar({ apply, menu = false }: { apply: (values: Filters) => void; menu?: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    apply({ text: String(values.get("text") ?? "").trim(), diet: String(values.get("diet") ?? ""),
      price: String(values.get("price") ?? ""), rating: String(values.get("rating") ?? ""),
      eta: String(values.get("eta") ?? ""), spice: String(values.get("spice") ?? "") });
  };
  return <form className="panel filter-bar" onSubmit={submit}>
    <div className="row search-row">
      <label className="search-field"><Search size={19} /><input name="text" aria-label={menu ? "Search the menu" : "Search restaurants and dishes"}
        placeholder={menu ? "Search the menu" : "Search restaurants or dishes"} maxLength={120} /></label>
      <button type="button" className="button secondary small" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}><Filter size={16} /> Filters</button>
      <button className="button primary small">Search</button>
    </div>
    <div className="filter-fields" hidden={!expanded}>
      <label>Diet<select name="diet" defaultValue=""><option value="">My profile</option>{Object.entries(diets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Maximum dish price (₹)<input name="price" type="number" min="0" max="1000000000" step="1" /></label>
      <label>{menu ? "Minimum dish rating" : "Minimum restaurant rating"}<input name="rating" type="number" min="0" max="5" step="0.1" /></label>
      <label>Maximum ETA (min)<input name="eta" type="number" min="0" max="100000" step="1" /></label>
      {menu && <label>Spice<select name="spice" defaultValue=""><option value="">Any level</option><option value="mild">Mild (0–1)</option><option value="medium">Medium (2–3)</option><option value="spicy">Spicy (4–5)</option></select></label>}
      <button type="reset" className="text-button" onClick={() => apply(emptyFilters)}>Reset filters</button>
    </div>
  </form>;
}

function Browse({ restaurantId }: { restaurantId?: string }) {
  const router = useRouter();
  const { setDraft, profile } = useSession();
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [cuisine, setCuisine] = useState("");
  const [offset, setOffset] = useState(0);
  const [key, setKey] = useState(0);
  const [result, setResult] = useState<Page<Restaurant> | Menu | null>(null);
  const [problem, setProblem] = useState("");
  const [loading, setLoading] = useState(true);
  const apply = (values: Filters) => { setOffset(0); setFilters(values); };
  const limit = restaurantId ? 12 : 8;
  useEffect(() => {
    const controller = new AbortController();
    const parameters = query({
      query: filters.text, diet: filters.diet, max_price: filters.price, max_eta_minutes: filters.eta,
      min_rating: restaurantId ? undefined : filters.rating, min_dish_rating: restaurantId ? filters.rating : undefined,
      cuisine: restaurantId ? undefined : cuisine, offset, limit,
      min_spice_level: filters.spice === "medium" ? 2 : filters.spice === "spicy" ? 4 : undefined,
      max_spice_level: filters.spice === "mild" ? 1 : filters.spice === "medium" ? 3 : undefined,
    });
    const path = restaurantId ? "restaurants/" + encodeURIComponent(restaurantId) + "/menu" : "restaurants";
    const id = window.setTimeout(() => {
      setLoading(true); setProblem("");
      void api<Page<Restaurant> | Menu>(path + parameters, { signal: controller.signal }).then((data) => {
        if (!controller.signal.aborted) setResult(data);
      }).catch((error: unknown) => {
        if (!controller.signal.aborted) { setProblem(errorText(error)); setResult(null); }
      }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 0);
    return () => { window.clearTimeout(id); controller.abort(); };
  }, [filters, cuisine, offset, limit, restaurantId, key, profile?.version]);
  const menu = result && "restaurant" in result ? result : null;
  const restaurants = result && "items" in result ? result : null;
  const page = menu?.menu ?? restaurants;
  const retry = () => setKey((value) => value + 1);
  const pageControls = page && (offset > 0 || page.has_more) ? <div className="pagination">
    <button className="button secondary small" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous</button>
    <span>{Math.floor(offset / limit) + 1}</span><button className="button secondary small" disabled={!page.has_more || loading} onClick={() => setOffset(offset + limit)}>Next</button>
  </div> : null;
  return <div className={restaurantId ? "two-columns menu-layout" : "two-columns home-layout"}>
    <div className="stack browse-main">
      {!restaurantId && <GenieHero />}
      {restaurantId && menu && <div className="restaurant-hero">
        <CatalogueImage src={restaurantImages(menu.restaurant.restaurant_id).cover} alt={"Illustrative " + menu.restaurant.cuisine + " spread"}
          sizes="(max-width: 850px) 100vw, 1000px" eager />
        <div className="restaurant-copy">
          <Link className="button light small" href="/"><ArrowLeft size={16} /> Restaurants</Link>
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
        {cuisine && <button className="text-button" onClick={() => { setCuisine(""); setOffset(0); }}>Show all cuisines</button>}</div>
        <div className="cuisine-grid">{cuisines.map((value) => <button key={value} aria-pressed={cuisine === value} onClick={() => { setCuisine(cuisine === value ? "" : value); setOffset(0); }}>
          <CatalogueImage src={cuisineImage(value)} alt="" className="cuisine-thumb" sizes="60px" />{value}</button>)}</div></section>}
      <FilterBar menu={Boolean(restaurantId)} apply={apply} />
      <section aria-busy={loading} className="stack">
        <div className="row between"><h2>{restaurantId ? "Menu" : cuisine || "Nearby restaurants"}</h2>
          {page && <span className="muted">{page.total_count} {restaurantId ? "dishes" : "restaurants"}</span>}</div>
        <Notice message={problem} retry={retry} />
        {loading && <Pending label={restaurantId ? "Loading menu" : "Loading restaurants"} />}
        {!loading && !problem && page?.items.length === 0 && <PanelEmpty title={restaurantId ? "No matching dishes" : "No matching restaurants"}>
          <p>Try a different search or ease your optional filters.</p></PanelEmpty>}
        {!loading && menu && menu.menu.items.length > 0 && <div className="card-grid dishes">{menu.menu.items.map((dish) => <DishCard key={dish.dish_id} dish={dish} />)}</div>}
        {!loading && restaurants && restaurants.items.length > 0 && <div className="card-grid">{restaurants.items.map((restaurant) => <RestaurantCard key={restaurant.restaurant_id} restaurant={restaurant} />)}</div>}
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

function RestaurantCard({ restaurant }: { restaurant: Restaurant }) {
  const art = restaurantImages(restaurant.restaurant_id);
  return <article className="panel restaurant-card">
    <CatalogueImage src={art.cover} alt={"Illustrative " + restaurant.cuisine + " spread"} /><div className="card-body">
      <div className="row between"><span className="eyebrow">{restaurant.cuisine}</span><span className="chip good">Open</span></div>
      <div className="restaurant-identity row"><CatalogueImage src={art.badge} alt="" className="restaurant-badge" sizes="40px" />
        <h3><Link href={"/restaurants/" + restaurant.restaurant_id}>{restaurant.name}</Link></h3></div>
      <div className="facts"><span><Star size={15} className="star" />{restaurant.rating.toFixed(1)}</span><span><Clock3 size={15} />{minutes(restaurant.min_eta_minutes)}</span>
        <span><MapPin size={15} />{restaurant.distance_km.toFixed(1)} km</span></div>
      {restaurant.matching_dishes[0] && <p className="restaurant-dish">{restaurant.matching_dishes[0].name}</p>}
      <div className="row between card-action"><strong>{restaurant.min_price_paise == null ? "See menu" : "From " + inr(restaurant.min_price_paise)}</strong>
        <Link href={"/restaurants/" + restaurant.restaurant_id} className="button secondary small" aria-label={"View menu for " + restaurant.name}>Menu <ArrowRight size={15} /></Link></div>
    </div>
  </article>;
}

export function HomePage() {
  const { phase, profile, issue, reloadSession } = useSession();
  if (phase === "guest") return <div className="guest-home"><GenieHero guest /></div>;
  if (phase === "error") return <Notice message={issue} retry={() => void reloadSession()} />;
  return <Protected><div className="welcome"><div><h2>What are you craving today?</h2><p>Discover good food in {profile?.city}.</p></div></div><Browse /></Protected>;
}

export function RestaurantPage({ id }: { id: string }) {
  return <Protected><Browse restaurantId={id} /></Protected>;
}

export function ScreenTitle({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="screen-title"><h1>{title}</h1>{children && <p>{children}</p>}</header>;
}
