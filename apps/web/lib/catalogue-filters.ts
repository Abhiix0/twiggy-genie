import { allergenLabels, cuisines, diets } from "./commerce";

const numeric = { max_price: 1_000_000_000, min_rating: 5, min_dish_rating: 5, max_eta_minutes: 100_000 };
const spices = { mild: [0, 1], medium: [2, 3], spicy: [4, 5] } as const;
type Spice = keyof typeof spices;

export function catalogueFilters(source: URLSearchParams) {
  const values = new URLSearchParams();
  const search = source.get("query")?.trim().slice(0, 120);
  const cuisine = source.get("cuisine");
  const diet = source.get("diet");
  const spice = source.get("spice");
  if (search) values.set("query", search);
  if (cuisines.some((name) => name === cuisine)) values.set("cuisine", cuisine!);
  if (diet && Object.hasOwn(diets, diet)) values.set("diet", diet);
  for (const [key, max] of Object.entries(numeric)) {
    const value = source.get(key);
    if (value && /^\d+(?:\.\d+)?$/.test(value) && Number(value) <= max &&
      (key.includes("rating") || Number.isInteger(Number(value)))) values.set(key, String(Number(value)));
  }
  if (spice && Object.hasOwn(spices, spice)) values.set("spice", spice);
  for (const allergen of new Set(source.getAll("exclude_allergens"))) {
    if (Object.hasOwn(allergenLabels, allergen)) values.append("exclude_allergens", allergen);
  }
  return values;
}

export function catalogueOffset(value: string | null) {
  return value && /^\d{1,6}$/.test(value) ? Math.min(Number(value), 100_000) : 0;
}

export function catalogueQuery(filters: URLSearchParams, menu: boolean, offset: number, limit: number) {
  const query = new URLSearchParams(filters);
  if (menu) {
    query.delete("cuisine");
    query.delete("min_rating");
  }
  const spice = query.get("spice") as Spice | null;
  query.delete("spice");
  if (spice) {
    const [min, max] = spices[spice];
    query.set("min_spice_level", String(min));
    query.set("max_spice_level", String(max));
  }
  query.set("offset", String(offset));
  query.set("limit", String(limit));
  return query.toString();
}

export function catalogueHref(path: string, values: URLSearchParams) {
  return values.size ? `${path}?${values}` : path;
}
