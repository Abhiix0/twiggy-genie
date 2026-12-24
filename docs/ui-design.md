# UI / UX specification — Twiggy Genie
**Design baseline:** approved concept direction, not literal implementation screenshots.

## Visual language
Original interface inspired by the supplied rounded, playful theme (not a copy of an existing healthcare interface). Food imagery, purple and yellow, soft white cards. Use Fredoka for brand/hero selectively; Plus Jakarta Sans for functional UI. Lucide icons. Buttons and controls only when actionable.

| Token | Value / intent |
|---|---|
| `--primary` | #795CE5 Genie purple |
| `--primary-strong` | #6243CD, contrast-safe interactive text when needed |
| `--accent` | #FFD54F yellow, dark ink text |
| `--canvas` | #F4F4F4 |
| `--surface` | #FFFFFF |
| `--lavender` | #EEE9FC |
| `--ink` | #202020 |
| `--muted` | #60616B |
| `--success-bg` | #E8F5D5, dark green text |
| `--warning-bg` | #FFF3D4, dark amber text |
| `--danger-bg` | #FCE5E8, dark maroon text |
| Radius | card 24px; input 16px; compact 12px; pill 999px |
| Spacing | 4px base; 8/12/16/24/32/48 grid |
| Motion | 150–250ms subtle, no animation blocking checkout; reduced-motion support |

Validate actual text/background contrast during implementation; do not assume a token passes AA. Never use colored dots as the sole diet indicator. Use a consistent responsive type scale (body 15–16px, heading 24–32px, hero 36–48px on desktop). Keep the chat composer accessible above safe-area inset.

## Responsive shell
Desktop >=1024px: constrained top nav (Home, Genie, Orders, Profile), location/identity/cart actions, max-width content with generous margins. Genie two main columns: chat and sticky cart (320–380px); no horizontal scroll. Tablet: fluid grid, collapsible cart. Mobile 320–767px: single column, bottom navigation, cart button/sticky bar opens accessible bottom sheet with focus trap, scroll and keyboard handling. Avoid overlapping sheet, bottom nav and composer. Tablet/desktop breakpoints may adapt to content, not phone model.

## Original mockups
These six images are supplied visual references from the design discussion; any food names, numbers, discounts, review counts or statuses shown are illustrative. Use the actual dataset and simulation labels in implementation.

### Home / desktop
![Home dashboard concept](assets/home-dashboard.png)

### Home / mobile
![Home mobile concept](assets/home-mobile.png)

### Genie / desktop
![Genie conversational workspace concept](assets/genie-workspace.png)

### Genie / mobile or recommendation details
![Recommendation concept](assets/recommendation-mobile.png)

### Restaurant / menu
![Restaurant menu concept](assets/restaurant-menu.png)

### Checkout / tracking
![Checkout and order tracking concept](assets/checkout-tracking.png)

## Screen requirements
| Route | Content hierarchy and behavior | Data source |
|---|---|---|
| / | greeting + location; hero with Genie input; suggestions; eight cuisine filters; nearby restaurants; active order indicator | catalogue search, profile, recent orders |
| /genie | conversation header; context chips; streaming turns; cards (dish ID, actual dish name, INR price, rating, ETA, diet, listed allergens); expandable tool trace; composer and live cart | Genie SSE + authoritative cart REST |
| /restaurants/[id] | actual name/cuisine/open state; menu categories/sort/filter; diet/spice/allergen metadata; accessible add/quantity actions; Ask Genie scoped to restaurant | get restaurant/menu + cart |
| /cart | line items, edits, total, delivery address, estimate, constraint results, preview and explicit confirm; high-value second-step dialog | cart + preview + checkout |
| /orders | active and history, timeline, details, cancel eligible orders, reorder as new validated cart | orders + SSE |
| /profile | identity, editable city/address/coords, diet selector, allergen multi-select, budget; MCP connection link; logout | profile |
| /login, /signup | labeled inputs, errors, session redirect, account creation | auth |
| /onboarding | city/address, diet, allergens, budget; explain simulated location/defaults | profile |
| /settings/connect | remote endpoint, issue/revoke scoped token, copy client configuration; evaluation curl separately documented | scoped token service |

The mockups do not explicitly show all utility states/routes; implement the above utility screens consistently rather than inventing additional visual references.

## Interaction details
- Home input launches Genie and preserves the exact user text; no automatic order.
- Dish cards render validated tool data. Illustrative WebP photos resolve by the canonical dish ID from the local manifest, with stable aspect ratios, appropriate alternative text and a neutral fallback. Restaurant covers are representative cuisine imagery, and typographic badges are illustrative identities.
- Restaurant card includes available eligible dishes or price range computed from filtered dishes, no fictitious review counts, discounts or fees.
- Cart stays visible on desktop and is reachable in one action on mobile. Display exact quantities, item subtotal, total and remaining default/active budget; when over, state by how much. Use zero fees unless independently specified by brief.
- A blocked add shows specific policy reason. Never show invalid item as successfully added. Disable only when necessary and explain; allow retry or alternate dish.
- Swap action is atomic; failure retains prior cart. When changing restaurant, ask before discarding existing items.
- Confirmation card: exact immutable preview items, total, address, ETA, expiry and constraints; explicit approve/reject; separate extra acknowledgement for >₹2,000; no generic “yes” for a different pending action.
- Track order on same screen or chat inline; progress labels map to simulator statuses. Label simulated orders and ETA.
- Chat traces: tool name, real execution state, duration, safe summary; details expandable. Never show tokens, internal prompts, raw sensitive addresses in logs or invented tool activity.
- Allergen language: “No listed peanut allergen” / “Matches listed catalogue constraints”. Data does not guarantee absence or cross-contact safety.
- Save preference changes explicitly, show carts needing edits, never auto-relax restrictions.
- Curated empty states: no matching food, no open restaurants, no orders, cart empty, chat empty, missing context; one relevant next action.

## Acceptance checklist
- Widths 360, 390, 768, 1024, 1440; keyboard-only route/test; no horizontal overflow or inaccessible sheet.
- Visible focus, semantic controls, reduced motion, text contrast checked, form errors announced.
- Slow SSE, disconnect/reconnect, error, expired auth, stale preview and simultaneous web/MCP edit tested.
- Exact data bindings; no hardcoded card results; loading and empty states; explicit confirmation required.
- Compare six reference images visually, adapt for actual data; no copy of unrelated source interface.

## P05 implementation

The app uses the approved purple and yellow palette, local Fredoka and Plus Jakarta Sans fonts, Lucide icons, round cards, desktop navigation and mobile bottom navigation. The Home hero, live side cart, Genie composer, mobile cart sheet and tracking timeline follow the approved references. Food images are representative illustrations. Names, dietary labels, listed allergens, prices, ETAs and availability come from the catalogue and cart APIs.

The Orders view polls the existing tracking endpoint with backoff and stops on terminal status. The cart and checkout surfaces show the backend’s total, version and policy checks. The Genie workspace shows live structured recommendations and restores persisted messages, tool traces and approvals from the conversation API. See the [P05 walkthrough and verification](p05-web.md).

## P06.5 visual refinements

The release keeps the approved Home hero, restaurant menu layout, live Genie cart and order timeline. It widens the desktop restaurant grid, gives tablet navigation room, adds a purple welcome canvas with the vegetable illustration, and uses a calmer grouped Profile layout. Genie uses a lavender frame and a white conversation area. The scooter in tracking illustrates the delivery simulation. Checkout uses a compact width, a plain delivery card, and a separate amber default-budget warning beside the diet and listed-allergen checks.

The same delivery form serves first-run setup, Profile and the Edit delivery details link from checkout. City-centre simulation is available with any manually entered address. The optional browser location action uses a permission prompt after the customer clicks and leaves the address editable. See the [P06.5 visual checks and walkthrough](p065-report.md).
