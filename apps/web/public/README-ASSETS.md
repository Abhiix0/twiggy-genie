# Twiggy Genie — catalogue imagery

Extract into the repository root. All new artwork lives under `apps/web/public/food/` and does not overwrite the existing Genie mascot.

The integrated package is resolved by `apps/web/lib/catalogue-images.ts`. `CatalogueImage` uses the existing Next.js image pipeline, lazy loading and fixed aspect ratios. Missing IDs or failed images use the neutral fallback. The original Genie mascot remains in `public/illustrations/`.

Run `npm test` in `apps/web` to check the manifest against the canonical JSON and validate its WebP targets. The check also verifies separate chicken, mutton, paneer, egg and vegetable biryani images.

## Integration

- `manifest.json` maps all 3,000 source dish IDs to representative food photographs, all 120 restaurant IDs to cover + badge paths, and all eight cuisines to covers. Paths are relative to the Next.js public web root.
- Select a dish photo by its original **dish ID** (including menu, cart, recommendation cards, checkout and order history). Do not choose images by a generic keyword such as rice or curry. The names can have size and combo suffixes: the 46 canonical dish designs intentionally serve all variants of the same base dish. An additional generic thali photo is optional.
- Restaurant photos are cuisine-based editorial spreads, not photographs of real premises. Use the mapped badge (original typographic monogram plus the source name's numeric suffix) to distinguish restaurants; these are not official logos.
- Keep the existing image fallback for a missing mapping. Use appropriate image dimensions, object-fit, lazy loading, and meaningful alt text. Render a source image only where useful.
- Decorative assets in `decor/` are for onboarding and order tracking. Mark them decorative when adjacent text communicates the same information.
- Images do not establish actual ingredients, serving size, diet or allergen safety. Label them as illustrative. Preserve source data and the authoritative preference/constraint badges.
- Do not expose untrusted restaurant descriptions or change the original catalogue fields. Confirm competition data redistribution rights before publishing the dataset-derived ID mapping.

## UI polish acceptance

1. Onboarding: expressive purple canvas, white readable form, decorative veggie cluster; no decorative overlap on mobile.
2. Location: address fields and optional user-initiated GPS. Preserve backend validation, use selected supported city, explicitly confirm GPS/address, clearly label city-centre estimates if location unavailable, no fabricated precise location. Never log or send coordinates to an external image or LLM service.
3. Home: retain purple hero, align grid with right-side cards and verify responsive navigation.
4. Genie: soft lavender workspace and unobtrusive empty-state decoration; keep active chat legible.
5. Profile: grouped preferences with subtle lavender surfaces; accessible controls.
6. Menus, cart and checkout: use mapped photos, distinct semantic warning for default-budget overage, keep approval stages. Compact desktop checkout width and remove unrelated food photo from address panel.
7. Orders: delivery scooter illustration in tracking, actual persistent timeline unchanged.
8. Validate 360/390/768/1280/1440px, no horizontal overflow, keyboard access, and actual browser flows. Run existing regression and CI-equivalent checks.

All photos are AI-generated, representative, and not source catalogue evidence. No actual restaurant photography or official restaurant logos are included.
