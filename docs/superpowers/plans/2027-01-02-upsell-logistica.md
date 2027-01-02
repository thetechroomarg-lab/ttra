# Venta cruzada sin retiros adicionales — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax for tracking. Implement only in the isolated branch; obtain production approval after actual UI review.

**Goal:** increase order margin with useful accessories, avoiding any additional supplier pickup and preserving the cart UI.

**Architecture:** a server-only compatibility and supplier eligibility policy, a single existing cart dialog and authoritative checkout pricing. The owner confirmed Alejo collects from every supplier in one final round each day; no manual pickup marker. An additional supplier is eligible if its merchandise appears in an existing active unfulfilled order registered during today in Córdoba. If evidence is absent, the same-supplier rule fails closed.

**Tech Stack:** Python/FastAPI, Supabase, existing vanilla JS/CSS and pytest/browser test infrastructure.

**Spec:** Private design approved in conversation, https://chatgpt.com/space/page_a153462c4a048191b99af3c64e0d4a13. Owner clarified daily round and rejected additional panel marker at 13:28 Córdoba.

## Global constraints

- New branch `feat/upsell-logistica` from verified current `origin/staging` f38fa754ebebf720fa66a354e043bd2db87431de. Work in isolated worktree only. No modification of existing checkout, production database, shared staging, or main without necessary approval.
- Keep existing charger eligibility, $20 Apple/$25 Samsung, one per eligible phone, visible first, optional. No additional discount on promotional chargers. Do not claim a phone lacks a charger if it is not established.
- Other suggested products must be compatible, current catalog items, same supplier as base product or an existing active unfulfilled order registered today for another supplier (Córdoba local calendar date). No unrelated supplier or unknown supplier, no inventory guarantee, never expose suppliers, wholesale cost, prior orders or customer data in the API or UI.
- Up to THREE compatible accessory suggestions besides the charger, ranked by safe contribution and compatibility; strictly greater than USD 20 contribution per suggested accessory even after applying the USD 5 promo and applicable discounts. For example, gross contribution USD 25 -> USD 20 after promo is ineligible, USD 25.01 -> USD 20.01 eligible before any other discounts. Do not pad results with ineligible accessories. USD 5 promotional discount on one eligible accessory chosen from the popup; no double promotions on that accessory. Preserve existing discounts on all unrelated lines; verify final margin after any discounts. Fail closed when cost/prices are missing. No automatic addition. Re-check eligibility, colors, stock, base line and current daily prior-order supplier set when confirming. Offer failure must not prevent ordinary cart use.
- Free shirt threshold USD 70 using existing profit calculation and current stock rules. No change to fee, shipping logic, gifts, wholesale policy or trade-in prices. Samsung trade-in separate study/approval.
- Existing code counts ordinary items for quantity discounts (USD 5 each for 2+, USD 7.50 for 6+); ensure an upsell $5 does not unintentionally double-discount or change the meaning of existing order totals. Preview and server must use a single consistent rule including atomic coupon/RPC path. No change to non-upsell behavior.
- Real UI screenshots and tests on staging or isolated preview for mobile and desktop, light/dark and other modes, before publishing. No real customer data, messages or orders during tests.

## Review focus

- Old, cancelled, delivered or undated orders do not activate other suppliers; no prior current-day order means same supplier only. The owner confirms end-of-day pickup, so no manual pickup marker.
- An offer may go stale between display and checkout because catalog, cost, provider, eligibility or route changes; invalidate only the stale promotion and let customer recover.
- A client cannot forge eligible accessory, base product, discount amount/quantity, daily supplier eligibility or expose other clients/profit data.
- Preserve current charger offer even when no compatible accessory is found or recommendation request fails.
- No duplicated modal, horizontal overflow at small mobile viewport, or inaccessible/blocked checkout; preserve keyboard/focus and event handling. Image viewing must reuse existing viewer, not a separate competing implementation; keep popup selections and restore focus/scroll after closing.

## Task 1 — baseline and threshold

- [ ] Run baseline targeted suite, then full suite before concluding. Test threshold 69.99 false, 70 true, 70.01 true in `tests/test_remeras.py` while preserving duplicate/stock/faltante cases. Observe fail at current 60. Change only `GANANCIA_LIMPIA_MINIMA_USD` in `web/remeras.py`; run tests; commit targeted files.

## Task 2 — eligibility policy and daily supplier accumulation

- [ ] Test prior order sequence Israel -> Franco -> Backup using synthetic provider IDs: one, two, then three eligible suppliers; current-day `pedidos.fecha` (Córdoba timezone), active rows (`borrado_en` absent, receipt not sent, valid detail) only. Prior old/cancelled/delivered/unknown rows excluded. Read only private minimal fields and never disclose prior orders or suppliers. Route union recalculated when displaying and submitting; no manual marker or new panel. If database query fails use current base supplier only.
- [ ] New `tests/test_upsell_logistica.py` first: same supplier with valid complement and known post-discount contribution >20 qualifies; exactly 20 or less and unknown cost excluded; incompatible/cross-supplier unknown/cancelled/completed/prior-date/unknown-date fails; active current-day prior order for other supplier qualifies; own charger path unchanged. Tests for two base products, duplicate candidates, catalog stale, unknown prices/costs, retail/wholesale.
- [ ] Implement `web/upsell_logistica.py`: pure `sugerencias(producto_base, catalogo, proveedores, costos, proveedores_pedidos_hoy, modo_precio, limite=3)` result sanitized to public product fields and promo eligibility only; curated category/port/model compatibility rules, never rank similarity as compatibility. Reuse existing `resolver_proveedor` in app. Add server endpoint in `web/app.py` for a base product and daily eligibility calculated by server, only public product details. No supplier info in JSON. Tests in `tests/test_app_upsell.py`; network errors return empty extras, charger unaffected. Run targeted tests; commit.

## Task 3 — cart price and order integration

- [ ] Write checkout unit/integration tests for explicit selected offer, price $5 once, quantity and coupons, post-discount contribution <=20/unknown margin, no double charger discount, stale supplier eligibility at submission, order remove, invalid color, unauthorized supplier, forged metadata, no change non-upsell order. Confirm failure against current app.
- [ ] Introduce authoritative validated upsell marker for one eligible line, price and order discount calculation in `web/app.py` and existing cart pricing code. Preserve `web/promo_cargador.py` special handling and receipt representation. Resolve quantity discount and atomic `guardar_pedido_con_descuento_mailing` calculation together (migration only if needed, no production DB execution); do not accept client-provided pricing/discount as proof. Checkout returns recoverable conflict for stale offer, never silent price increase/extra purchase. Ensure manual/retail/wholesale code paths remain intact. Update migration contract tests if required. Run tests and commit.

## Task 4 — single dialog integration

- [ ] Write UI tests (existing browser cart flow and JS unit tests) asserting charger first, compatible extras only, no popup if no offer, charger remains even when fetch fails, never auto-add, exact add/remove behavior, close/skip, three selected extras one discount, only eligible items displayed, no duplicated dialog, stable nav/focus. Test each suggested item photo button, exact catalog image/color/authorized reference, existing watermark + blurred backdrop and one Cerrar CTA, no-image graceful fallback, return focus and retain selection, no duplicate dialogs. Red before edits.
- [ ] Extend `web/static/carrito.js` and `web/static/carrito.css` preserving existing cart event and flight animation; use dialog with charger warning, at most three complementary cards, discount once, summary and skip. Reuse existing `web/static/catalog-images.js` viewer `abrirVisor` via a supported exported helper (lookup `ttraImagenProducto`, use resolved zoom source and fallback), `web/static/catalog-images.css` and unmodified `watermark-ttra.svg`. Compact icon/photo button opens same viewer and restores focus to that button without losing selections; no new competing CSS overlay, keep one visible close CTA. Theme from existing CSS custom properties; fit 320px and touch targets; no horizontal scroll. No retailer supplier names. Update checkout data persistence and relevant view code as required; run JS/browser tests, commit.

## Task 5 — regression and approval

- [ ] Run complete pytest and existing JS test commands, record exact actual results and failures. Test no real sends or orders. Capture desktop/mobile screenshots for all important states and themes; validate actual behavior against prototype. Verify no regression in cart, pricing, codes, receipt issuance, promo, navigation, Plan Canje. Review diff, branch base and status.
- [ ] Present tested preview with branch/commit and results; request approval before any production or shared staging deployment not already agreed. Preserve existing changes on Mac. Use owner-confirmed daily logic, not a guessed pickup marker; no new suppliers without valid current-day evidence.
