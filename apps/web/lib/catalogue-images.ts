import manifest from "../public/food/manifest.json" with { type: "json" };

type RestaurantArtwork = { cover: string; badge: string };
type CatalogueManifest = {
  schema_version: number;
  dish_images: Record<string, string>;
  restaurant_images: Record<string, RestaurantArtwork>;
  cuisine_images: Record<string, string>;
};

const catalogue: CatalogueManifest = manifest;
const localArtwork = /^\/food\/(?:dishes|cuisines|restaurant-badges)\/[a-z0-9-]+\.webp$/;

function usable(path: string | undefined): string | null {
  return catalogue.schema_version === 1 && path && localArtwork.test(path) ? path : null;
}

export function dishImage(id: string): string | null {
  return usable(Object.hasOwn(catalogue.dish_images, id) ? catalogue.dish_images[id] : undefined);
}

export function restaurantImages(id: string) {
  const entry = Object.hasOwn(catalogue.restaurant_images, id) ? catalogue.restaurant_images[id] : undefined;
  return { cover: usable(entry?.cover), badge: usable(entry?.badge) };
}

export function cuisineImage(cuisine: string): string | null {
  return usable(Object.hasOwn(catalogue.cuisine_images, cuisine) ? catalogue.cuisine_images[cuisine] : undefined);
}
