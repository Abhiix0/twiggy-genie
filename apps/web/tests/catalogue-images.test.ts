import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";

import { cuisineImage, dishImage, restaurantImages } from "../lib/catalogue-images.ts";
import { cuisines } from "../lib/commerce.ts";
import manifest from "../public/food/manifest.json" with { type: "json" };

const publicRoot = new URL("../public/", import.meta.url);
const dataset = new URL("../../../data/twiggy_genie_v1/", import.meta.url);
type SourceRow = { id: string; name: string; cuisine: string };
const source = (table: string): SourceRow[] => JSON.parse(readFileSync(new URL(table + ".json", dataset), "utf8"));

function checkPhotos(paths: Iterable<string | null>) {
  for (const path of new Set(paths)) {
    assert.ok(path, "Every mapped source ID must resolve");
    const file = readFileSync(new URL(path.slice(1), publicRoot));
    assert.equal(file.toString("ascii", 0, 4), "RIFF", path);
    assert.equal(file.toString("ascii", 8, 12), "WEBP", path);
  }
}

test("all canonical dishes, restaurants, and cuisines resolve to local WebP assets", () => {
  const dishes = source("dishes");
  const restaurants = source("restaurants");
  assert.equal(dishes.length, 3000);
  assert.equal(restaurants.length, 120);
  assert.deepEqual(Object.keys(manifest.dish_images).sort(), dishes.map(({ id }) => id).sort());
  assert.deepEqual(Object.keys(manifest.restaurant_images).sort(), restaurants.map(({ id }) => id).sort());
  assert.deepEqual(Object.keys(manifest.cuisine_images).sort(), [...cuisines].sort());
  const art = restaurants.map(({ id }) => restaurantImages(id));
  assert.equal(new Set(art.map(({ badge }) => badge)).size, 120);
  checkPhotos(dishes.map(({ id }) => dishImage(id)));
  checkPhotos(art.flatMap(({ cover, badge }) => [cover, badge]));
  checkPhotos(cuisines.map(cuisineImage));
  const counts = { dishes: 47, cuisines: 7, "restaurant-badges": 120, decor: 2 };
  for (const [folder, count] of Object.entries(counts)) {
    const paths = readdirSync(new URL(`food/${folder}/`, publicRoot));
    assert.equal(paths.length, count);
    checkPhotos(paths.map((path) => `/food/${folder}/${path}`));
  }
});

test("present biryanis use five distinct canonical photographs across size variants", () => {
  const expected = {
    "Hyderabadi Chicken Biryani": "hyderabadi-chicken-biryani",
    "Mutton Biryani": "mutton-biryani",
    "Paneer Biryani": "paneer-biryani",
    "Egg Biryani": "egg-biryani",
    "Veg Dum Biryani": "veg-dum-biryani",
  };
  const dishes = source("dishes");
  for (const [name, slug] of Object.entries(expected)) {
    const variants = dishes.filter((item) => item.name.split(" (")[0] === name);
    assert.ok(variants.length);
    for (const { id } of variants) assert.equal(dishImage(id), `/food/dishes/${slug}.webp`);
  }
});

test("unknown IDs and non-canonical keys leave a neutral visual fallback", () => {
  for (const key of ["D9999", "d0001", "constructor", "__proto__", "https://example.test/x.webp"]) {
    assert.equal(dishImage(key), null);
    assert.deepEqual(restaurantImages(key), { cover: null, badge: null });
    assert.equal(cuisineImage(key), null);
  }
});
