# Conventions

Rules the code alone doesn't show. Decision numbers (Dn) refer to `docs/DECISIONS.md`.

## Stack
Django + DRF monolith (`backend/`, uv) + React/TS/Tailwind SPA (`frontend/`, Vite, pnpm), PostgreSQL, Caddy, Docker Compose on one VPS. No Celery/Redis in Release 1 (D3).

## Ownership
- Backend + infra and frontend are owned by different developers (D13). `openapi.yaml` is the contract; backend merges a milestone's endpoints first.
- D1, D2, D8 and D10 change only by agreement of both sides.
- Backend is tested with pytest and Swagger UI (`/api/docs`); no hand-made HTML test pages.

## Money, tax and stock
- Money is `Decimal`/`numeric(14,2)`, qty `numeric(12,3)`, rates `numeric(6,4)`; amounts travel as JSON strings. Never use float for money or qty (D6).
- Totals, discounts and VAT are computed only on the server (`/api/cart/quote`); the SPA never does tax maths (D8).
- VAT is extracted once per tax category from VAT-inclusive totals, half-up to 2 dp; line totals round to whole TZS (D6).
- Tax rates come from `TaxRate` by jurisdiction and EAT date; never hard-code a rate.
- Sales, sale lines, payments, stock movements and closed register sessions are never updated or deleted; Postgres triggers enforce it. Corrections are voids or adjustments (D7).
- Every stock change goes through the inventory service and writes a StockMovement; balance must equal the sum of movements.
- Checkout talks to fiscal only via the `FiscalAdapter` + `FiscalSubmission` outbox (D9).

## Code
- Business logic lives in each app's `services.py`; views stay thin.
- Every new API endpoint declares a permission and is added to the route-permission test.
- Regenerate `openapi.yaml` and the TS client after any API change; CI fails on a stale schema.
- Store timestamps in UTC; "today"/"same day" mean the EAT (Africa/Dar_es_Salaam) date. Display DD/MM/YYYY, TZS without decimals.

## Pitfalls
- Checkout locks rows in a fixed order: the register session row, then the sale counter row, then stock balances sorted by `product_id`. Void and close lock the session row first too. Changing the order risks deadlocks between tills (D5).
- Sale numbers must stay gap-free: allocate inside the sale transaction, never from a Postgres sequence.
- Concurrency and trigger tests need real Postgres, not SQLite.
- Sessions use `SESSION_SAVE_EVERY_REQUEST`; any background polling from the SPA would defeat the 30-minute idle timeout.
- Internal receipts must always say "Not a fiscal receipt" and never carry fiscal marks (BR-010).
