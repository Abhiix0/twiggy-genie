export const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"] as const;
export const diets = { veg: "Vegetarian", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-vegetarian" } as const;
export const allergenLabels = {
  dairy: "Dairy", gluten: "Gluten", soy: "Soy", peanut: "Peanuts",
  tree_nut: "Tree nuts", egg: "Egg", shellfish: "Shellfish",
} as const;
export const cuisines = ["Biryani", "North Indian", "South Indian", "Chinese", "Street Food", "Healthy", "Desserts", "Seafood"] as const;
export type Diet = keyof typeof diets;
export type Allergen = keyof typeof allergenLabels;
export type City = typeof cities[number];
export type CartConstraints = {
  max_total: number | null; max_eta_minutes: number | null; diet: Diet | null; exclude_allergens: Allergen[];
};
export type Address = {
  city: City; address_text: string; lat: number; lng: number;
  coordinate_source: "demo_city_center" | "user_supplied";
};
export type Profile = Address & {
  diet: Diet; allergens: Allergen[]; default_budget_paise: number; version: number;
};
export type Dish = {
  dish_id: string; restaurant_id: string; name: string; veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean; spice_level: number; allergens: Allergen[]; price_paise: number;
  eta_minutes: number; rating: number; available: boolean; constraint_match?: boolean;
};
export type Restaurant = {
  restaurant_id: string; name: string; city: City; cuisine: string; rating: number;
  is_open: boolean; open_hours: string; price_band: number; distance_km: number;
  min_price_paise: number | null; min_eta_minutes: number | null; matching_dishes: Dish[];
};
export type Page<T> = { items: T[]; total_count: number; limit: number; offset: number; has_more: boolean };
export type Menu = { restaurant: Restaurant; menu: Page<Dish> };
export type Check = { code: string; passed: boolean; message: string };
type ActiveLimits = { max_total_paise: number | null; max_eta_minutes: number | null };
export type Line = {
  dish_id: string; name: string; quantity: number; unit_price_paise: number; line_total_paise: number;
  veg_type: Dish["veg_type"]; allergens: Allergen[]; jain_friendly: boolean;
};
export type Cart = {
  cart_id: string; version: number; restaurant_id: string | null;
  items: { dish: Dish; quantity: number; line_total_paise: number }[];
  total_paise: number; default_budget_paise: number; request_budget_paise: number | null;
  budget_remaining_paise: number; eta_minutes: number | null; checks: Check[];
  active_constraints?: ActiveLimits;
  requires_budget_override: boolean; requires_high_value_confirmation: boolean;
};
export type Quote = {
  cart_version: number; profile_version: number; restaurant_name: string; delivery_address: Address;
  items: Line[]; total_paise: number; eta_minutes: number; default_budget_paise: number;
  active_constraints?: ActiveLimits;
  checks: Check[]; requires_budget_override: boolean; requires_high_value_confirmation: boolean;
};
export type Preview = Quote & { confirmation_id: string; expires_at: string };
export const lifecycle = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] as const;
export type OrderStatus = typeof lifecycle[number] | "CANCELLED";
export type Order = {
  order_id: string; restaurant_name: string; delivery_address?: Address; status: OrderStatus;
  total_paise: number; eta_minutes: number; remaining_minutes: number; created_at: string;
  items: Line[]; events: { status: OrderStatus; at: string }[]; cancellable: boolean;
};
export type Tracking = Omit<Order, "delivery_address" | "eta_minutes" | "created_at"> & {
  restaurant_id?: string;
};
export type MealPeriod = "breakfast" | "lunch" | "evening" | "dinner" | "late_night";
export type MealPick = Dish & { restaurant_name: string; previous_orders: number };
export type MealPicks = { period: MealPeriod; items: MealPick[]; favourites: MealPick[]; matched_period: boolean };
export type Pending = { preview_id: string; expires_at: string; stage: "ordinary" | "budget" | "high_value" | "placing" | "uncertain"; quote: Quote };
export type Conversation = { id: string; title: string; version: number; updated_at: string; pending: Pending | null; last_order_id: string | null; constraints: CartConstraints };
export type Trace = { sequence: number; name: string; duration_ms: number; outcome: string };
export type Turn = { id: string; user: string | null; assistant: string | null; status: string; tools: Trace[] };
export type History = { conversation: Conversation; turns: Turn[];
  recommendations?: (Dish & { restaurant_name: string })[]; recommendation_portions?: number };

const money = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2,
});
export const inr = (paise: number) => money.format(paise / 100);
export const minutes = (value: number | null | undefined) => value == null ? "ETA unavailable" : String(value) + " min";
export const clockTime = (value: string) => new Date(value).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
export const statusText: Record<OrderStatus, string> = {
  PLACED: "Order placed", ACCEPTED: "Restaurant accepted", PREPARING: "Preparing your food",
  OUT_FOR_DELIVERY: "Out for delivery", DELIVERED: "Delivered", CANCELLED: "Cancelled",
};
