# Decisions

Each entry: decision, why, alternatives rejected, date.

## D1. Modular Django monolith with a same-origin React SPA
- **Decision:** One Django + DRF project (`backend/`) with one app per domain; React + TS + Tailwind SPA (`frontend/`, Vite) served by Caddy, which proxies `/api` and `/admin` to gunicorn.
- **Why:** One store, 1–2 tills; same origin means no CORS and cookie auth just works. Stack follows PRD Appendix B.
- **Rejected:** Separate API and frontend origins (CORS, token storage); microservices (no need at this scale).
- **Date:** 2026-12-08

## D2. Session cookie + CSRF auth, 30-minute idle timeout
- **Decision:** Django session (HttpOnly, Secure, SameSite=Lax) + CSRF; `SESSION_COOKIE_AGE=1800`, `SESSION_SAVE_EVERY_REQUEST=True`; no background polling.
- **Why:** Simplest secure option for a same-origin SPA; meets NFR-003 idle timeout.
- **Rejected:** JWT in browser storage (XSS exposure, harder revocation and idle timeout).
- **Date:** 2026-12-08

## D3. Celery and Redis deferred to Release 2
- **Decision:** No Celery or Redis in R1. Reports are synchronous SQL; backups run from cron; sessions and cache live in Postgres.
- **Why:** No R1 job needs a worker; two extra services on one VPS add silent failure modes. Departs from PRD Appendix B on purpose.
- **Rejected:** Celery + Redis from day one, as Appendix B lists.
- **Date:** 2026-12-08

## D4. Manager approval by PIN, single-use approval token
- **Decision:** Manager types their own hashed 4–6 digit PIN on the cashier's screen; `POST /api/approvals` returns a single-use token bound to action, cashier and request-payload hash; the action consumes it in its own transaction; audit log records both users. PIN attempts are rate-limited.
- **Why:** Fast at the till; approval can't be replayed for another action.
- **Rejected:** Manager full sign-in per approval (slow at the till).
- **Date:** 2026-12-08

## D5. Gap-free sale numbers per branch
- **Decision:** A per-branch counter row, locked `SELECT … FOR UPDATE` inside the sale transaction; format `<BRANCH_CODE>-<000001>`, no yearly reset. Lock order: the cashier's register session row first, then the counter row, then stock balances by `product_id`. Checkout, void and register close all lock the session row before anything else.
- **Why:** Fiscal systems expect gap-free sequences; a rolled-back sale rolls back its number. Locking the session row stops a sale from landing in a session that is being closed, because a sale insert takes only KEY SHARE on the session and would not wait for the close.
- **Rejected:** Postgres sequence (gaps on rollback).
- **Date:** 2026-12-08; session row added to the lock order 2026-12-08 (M6).

## D6. Money, quantity and VAT rules
- **Decision:** Money `numeric(14,2)`, quantities `numeric(12,3)`, rates `numeric(6,4)`; amounts travel as JSON strings. Line totals round half-up to whole TZS. Discounts are whole TZS (a percentage rounds half-up). A sale discount is spread over lines pro rata in whole TZS: each share rounds down and the leftover shillings go one each to the largest lines, largest first. VAT is taken out of the VAT-inclusive totals once per tax category: `gross × rate / (100 + rate)`, rounded half-up to 2 dp.
- **Why:** NFR-002 needs exact decimals. Per-category VAT matches how fiscal Z-reports group VAT.
- **Rejected:** Rounding VAT per line (category totals drift); floats.
- **Date:** 2026-12-08; whole-TZS discount spread clarified 2026-12-08 (M9).

## D7. Integrity enforced in the database
- **Decision:** Postgres triggers (RunSQL migrations) reject UPDATE/DELETE on sale lines, payments and stock movements. On sales, only completed→voided and the fiscal fields may change, and a closed register session rejects every update. Model `save()`/`delete()` guards come second. `idempotency_key` is `UNIQUE NOT NULL` with a stored request hash: same hash returns the original sale, different hash returns 409.
- **Why:** BR-002/BR-003/FR-044 must hold even against bugs and admin edits.
- **Rejected:** Application-only checks.
- **Date:** 2026-12-08

## D8. Totals computed only on the server
- **Decision:** A stateless `POST /api/cart/quote` returns line totals, discounts, VAT by category and total due; the SPA never does tax maths.
- **Why:** One implementation of VAT/discount logic, tested once.
- **Rejected:** Shared TS + Python calculation code (two implementations drift).
- **Date:** 2026-12-08

## D9. Fiscal adapter seam with an outbox
- **Decision:** `FiscalAdapter` protocol (`submit_sale`, `submit_void`, `daily_close`) chosen from the store's jurisdiction + provider setting; R1 ships `NotConfiguredAdapter`. Checkout writes a `FiscalSubmission` outbox row in the same transaction. Receipts are built from a separate `ReceiptDocument`.
- **Why:** R2 adds ZRA/TRA without touching checkout (fiscal-ready req. 6).
- **Rejected:** Calling the fiscal API inside checkout (couples checkout to an external service).
- **Date:** 2026-12-08

## D10. Tooling
- **Decision:** uv (Python), pnpm (JS); pytest + pytest-django + factory_boy + hypothesis; vitest + Testing Library; Playwright e2e; ruff, mypy (django-stubs, drf-stubs), eslint (typescript-eslint), `tsc --noEmit`; drf-spectacular → committed `openapi.yaml` → openapi-typescript + openapi-fetch. CI fails on a stale schema.
- **Why:** Mainstream, well-documented tools; typed client keeps API and SPA in step.
- **Rejected:** pip-tools/poetry, npm/yarn (slower, no added value here).
- **Date:** 2026-12-08

## D11. Hosting on one VPS with Docker Compose
- **Decision:** Docker Compose on one Linux VPS: Caddy (auto HTTPS), gunicorn/Django, Postgres; nightly `pg_dump` shipped off-site by cron.
- **Why:** User choice; cheapest setup that meets NFR-005/006 for one store.
- **Rejected:** Server PC in the store (power/backup risk); managed PaaS (cost).
- **Date:** 2026-12-08

## D13. Backend/frontend ownership split
- **Decision:** One developer owns backend and infra; a teammate owns the frontend and its architecture. `openapi.yaml` is the contract, and BE merges each milestone's endpoints first. D1, D2, D8 and D10 change only by agreement of both sides.
- **Why:** Lets both work in parallel without breaking each other; keeps money logic in one place.
- **Rejected:** One person building full vertical slices; hand-written HTML test pages (Swagger UI and pytest cover API testing).
- **Date:** 2026-12-08

## D12. Release 1 scope choices
- **Decision:** R1 includes held sales (FR-039), carton→piece conversion (FR-015) and retail/wholesale tiers (FR-016). Swahili labels (FR-064) are deferred to R2. Quantities allow 3 decimals only for units flagged `allows_fraction` (kg, litre).
- **Why:** User choice, 2026-12-08.
- **Rejected:** All four Should items; whole-unit-only quantities.
- **Date:** 2026-12-08

## D14. Product and receipt cost is visible to stock keepers
- **Decision:** Anyone with `manage_products` or `receive_stock` (owner, manager, stock keeper) sees `last_cost` and receipt `unit_cost`. Cashiers never do, and the POS search never returns cost. Cost and stock value on the stock-on-hand screen, and later reports, still need `view_cost_profit`.
- **Why:** Stock keepers type the cost in and need to see it to correct mistakes.
- **Rejected:** Hiding cost from everyone without `view_cost_profit` (keepers could not check or fix what they entered).
- **Date:** 2026-12-08

## D15. Who sees which sales, and how a void is recorded
- **Decision:** Users with `view_reports` or `void_sale` (owner, manager) see every sale in history, sale detail and receipts; everyone else sees only sales they made, and gets 404 for the rest. A void needs the voider's open register session; it writes a `Void` row (immutable, one per sale) that names the voider, the authorising manager and that session. Each payment gets a reversal `Payment` (`is_reversal`) of the amount it applied, so cash paid back is the cash kept, not the cash tendered. The session a reversal counts against is read through `sale.void.register_session`. Void approvals are bound to the sale id and the reason.
- **Why:** PRD: cashiers see their own sales history. Whoever may void any sale must be able to find it. Linking reversals through the void keeps the spec's payment model unchanged.
- **Rejected:** A `register_session` column on every payment (it would duplicate the sale's session on every normal payment); hiding receipts only in the history list (sale ids are guessable).
- **Date:** 2026-12-08 (M10).

## D16. Register close: what a session counts, and who accepts a variance
- **Decision:** A session counts the sales made in it and the voids done in it. A sale voided later still counts in the session that made it; the void and the cash it paid back count in the voider's session. Cash received is what customers handed over, before change. The closing summary adds up each sale's stored VAT breakdown per tax category and rate, with voided amounts shown apart, and per payment method shows received, reversed and net. A variance above the threshold, either way, needs a note. The closer then also needs a manager's `register_variance` approval, bound to the session, counted cash and note, unless they hold `approve`; then they accept it themselves and are recorded as the approver. Approving a variance needs only `approve`. Only the cashier who opened a session closes it. Users with `view_reports` see every session and X-report; everyone else sees only their own. In the database, a closed session and its closing summary reject UPDATE and DELETE, and a sale or void can only be inserted against an open session.
- **Why:** With these rules a session's figures are fixed once it closes, even when one of its sales is voided later, and adding up the sessions gives the day's net. Summing the stored VAT keeps the summary equal to the receipts. The spec's permission list has no code for variances, and the PRD gives that approval to managers.
- **Rejected:** Counting a void in the session that made the sale (it would change a closed session); working out VAT again on session totals (it could differ from the receipts by rounding); a new `approve_variance` permission code.
- **Date:** 2026-12-08 (M11).

## D17. Stock adjustments and the negative-stock override
- **Decision:** Users with `receive_stock` record stock adjustments: a counted qty with the qty the stock showed when counting, or a delta, plus a reason (damage, expiry, theft, count correction) and an optional note. Users with `stock_adjust` adjust without approval. Everyone else needs a manager's `stock_adjust` approval by PIN, bound to that exact request. Approvers need `approve` and `stock_adjust`. A count changes the stock by counted − shown, applied to the latest balance, so sales made since the count are kept. Adjustments never create or worsen negative stock, whatever `allow_negative_stock` says; one that raises negative stock is allowed. Adjustments are immutable (DB trigger), and a wrong one is corrected by a new adjustment. `allow_negative_stock` lets sales take stock below zero, and each time one does, a `stock.negative_override` audit row names the product, the resulting qty and the sale. The low-stock list shows active products with qty ≤ `min_stock`, largest deficit first.
- **Why:** The PRD says stock keepers adjust and managers approve. Applying a count's change to the latest balance keeps a till's sales during the approval, which setting the stock to the count would undo. Binding the approval to the request, not the live balance, means those sales do not spoil it. The override exists so that sales are not blocked, not so that stock can be corrected below zero.
- **Rejected:** A separate adjustment permission for keepers (the spec's list has none, and approval covers it); setting the stock to the counted qty (it undoes sales made since the count); binding approvals to the balance at approval time (any sale would spoil the approval).
- **Date:** 2026-12-09 (M12).

## D18. Product CSV import
- **Decision:** The import only creates products; a row whose SKU or barcode already exists is flagged, never used to update that product. Preview and confirm both take the uploaded file and check it the same way. Confirm checks it again inside the transaction that creates the products, so a SKU or barcode taken since the preview is listed as an error. Imports run one at a time (a transaction-scoped advisory lock), so two files with the same SKUs cannot deadlock; a product form insert that races past the check rolls the whole import back (409). Every row that shares a SKU (case ignored) or barcode with another row in the file is flagged, not just the later copies. A category name that does not exist yet is created. `opening_qty` writes an `opening` movement and needs `receive_stock` as well as `manage_products`; blank or 0 records none. Row numbers count the header as row 1. Files are UTF-8 (BOM allowed) with LF or CRLF line endings, at most 5 MB and 10,000 rows. Rows using the template's example SKUs are refused.
- **Why:** An import that could overwrite prices or barcodes would make spreadsheet mistakes hard to see and hard to undo; product edits stay on the product form with their price history. Sending the file again keeps the server stateless and nothing is staged half-saved. Flagging every copy of a duplicate makes the user decide which one is right. Opening stock is the stock keeper's job, the same as on the opening-stock screen.
- **Rejected:** Upsert by SKU (silent price changes); a staged import table keyed by a preview id (a new model and cleanup, for no gain at 5,000 rows); keeping the first copy of a duplicate; refusing unknown categories (the owner would have to create each one first).
- **Date:** 2026-12-09 (M13).

## D19. Report figures, report access and the setup checklist
- **Decision:** A sale counts on the EAT date it was made. Gross sales are the VAT-inclusive line totals, before discounts, of every sale made in the period, voided later or not. Discounts are those sales' line and sale discounts. Voids are what the voided ones among them came to after their discounts. Net sales = gross − discounts − voids, which equals the totals of the sales that stand, and VAT is the VAT in those. The transaction count is the sales that stand. Top products count only sales that stand, valued after discounts. The daily summary, sales detail, payment summary and dashboard all use these sums, filtered by EAT dates (default today, at most 366 days) and optionally by cashier; days without sales show zeros. They need `view_reports`, so stock keepers and cashiers see none of them. Stock on hand, stock movements and register sessions stay the existing endpoints: stock keepers keep stock on hand and movements, and cost and stock value there still need `view_cost_profit` (D14). The setup checklist needs `manage_settings` (the owner). A step is done when the store has its legal name, address, phone and TIN (and VRN when VAT registered); every tax category has a rate in effect today for the store's jurisdiction; and there is at least one active payment method, active product, active till and active user besides the owner.
- **Why:** Voids are same-day only, so counting a void on its sale's day loses nothing and keeps each day's figures fixed once the day is over. Building every report from the same sums is what makes the daily summary equal the sales detail and the dashboard equal today's summary. Checkout needs a rate for every category, so a missing one would block sales.
- **Rejected:** Counting voids on the day they were done (the same as the sale's day while voids are same-day only, and a second date to filter on); separate financial copies of stock on hand and movements (the existing ones already hide cost); counting voided sales as transactions.
- **Date:** 2026-12-09 (M14).

## D20. Held carts
- **Decision:** A held cart keeps only products and quantities, with the SKU, name and quoted total as at hold time for the held list; discounts and price overrides are not held, so the cashier re-applies them after resuming. Holding quotes the cart first and refuses one that could not be sold now. Held carts never touch stock. Whoever held a cart can always resume it, and `resume_held` resumes anyone's; cashiers keep `resume_held` by default (the M1 role defaults), so they resume each other's carts unless it is revoked. Others see only their own carts in the list. Resuming needs an open register session, locks the session row and then the held cart row, and re-quotes the cart at current prices and rates; lines whose product was deactivated or removed, or whose qty no longer suits the unit, are dropped and returned with a reason. A cart resumes once: concurrent resumes give one winner and the rest get 409. If the quote fails, nothing changes and the cart stays held. Carts from earlier EAT days stay listed until resumed or deleted. Deleting needs `approve` (a manager), works on any cart not yet resumed, and the audit log keeps the cart's contents.
- **Why:** Approvals are bound to the prices and totals of the moment, and resuming re-prices the cart, so a held approval would be refused anyway. With 1–2 tills, a cart held at one till or by one cashier is often finished at another; revoking `resume_held` limits a cashier to their own carts. A cart resumed away from an open till would leave the held list with nowhere to be sold.
- **Rejected:** Holding discounts and overrides with their approval tokens (the tokens would not match the re-quoted cart); removing `resume_held` from the cashier role (blocks hand-overs between tills); letting cashiers delete held carts (resuming and clearing the cart does the same and leaves a trace); soft-deleting held carts (the audit log already keeps them).
- **Date:** 2026-12-09 (M15).

## D21. Purchase units and receiving in them
- **Decision:** A product may have a purchase unit and a conversion factor (sale units in one purchase unit, e.g. 1 carton = 24 pieces); both are set or both are empty. The factor is above 0, and whole when the sale unit is whole; a fractional factor is allowed for kg or litre. Receipt lines say whether qty and unit cost are in the purchase unit (`in_purchase_unit`, default the sale unit). The purchase qty must suit the purchase unit, and qty × factor must suit the sale unit and fit in 3 decimals. Each line fixes its unit, factor, sale-unit qty and sale-unit cost (unit cost ÷ factor, half-up to 2 dp) when the draft is saved; confirming uses those figures, so a later change to the factor alters neither confirmed receipts nor drafts. The `receipt` movement's qty is in the sale unit and it keeps the purchase qty and unit for reference. `last_cost` becomes the sale-unit cost. Selling is always in the sale unit.
- **Why:** The keeper confirms what the draft showed, e.g. "3 carton = 72 piece"; re-reading the factor at confirm could change stock behind their back. Stock, cost and sales all stay in one unit, so the ledger and the till need no conversion.
- **Rejected:** Converting at confirm with the factor then in force (a draft could change between saving and confirming); a list of units per product (one purchase unit covers FR-015); selling by carton (out of scope for M16).
- **Date:** 2026-12-09 (M16).

## D22. Retail and wholesale price tiers
- **Decision:** A product may have a wholesale price; empty means it has none. Each sale has a price tier, retail by default, which the cashier picks in the quote, checkout and hold requests; no permission is needed. A line's list price is the product's price in that tier, and a product without a wholesale price is charged at retail, with `falls_back` set on its quote line so the till can say so. The sale stores its tier, and each line stores the tier whose price it used and the unit price charged. A price override is measured against the tier's list price, so asking for the wholesale price at wholesale is no override. Every quote checks discounts against the prices of the chosen tier, so switching tiers re-checks the limits. Line approvals are bound to the sale's tier as well as the product and qty, and the sale discount's to the total before it, so an approval given at one tier never covers the other. The approval request takes `price_tier` for a line (left out: retail), and the 403 lists it. A held cart keeps its tier; carts held before tiers resume at retail. Setting, changing or clearing the wholesale price writes price history (empty old or new value) and the product audit; a zero wholesale price needs `confirm_zero_price`, as retail does. The checkout request hash includes the tier only when it is wholesale.
- **Why:** FR-016 has the cashier choose the tier per sale, with no permission named. A fixed amount off is a larger share of a cheaper wholesale line, so an approval given at retail would let a discount through above the limit the manager agreed to. Keeping the tier on held carts means a wholesale customer's cart is not re-priced at retail on resume. Leaving retail out of the hash keeps retries of sales made before tiers matching.
- **Rejected:** A permission for wholesale sales (FR-016 names none; ask the owner if one is wanted); a tier per line (the PRD says per sale); refusing a wholesale sale that has products without a wholesale price (the spec says fall back); binding line approvals to the line total (the till would have to send a figure it did not choose, where the tier is its own choice).
- **Date:** 2026-12-09 (M17).

## D23. Excel template with dropdowns, and .xlsx import
- **Decision:** The import template downloads as an .xlsx workbook. Unit and Tax category have dropdowns that refuse other values, filled from the `Unit` table and `TaxCategory` when the template is downloaded. Category has a dropdown of the existing categories that only warns on a new name, because the import still creates missing categories (D18); with no categories yet it stays free text. The lists sit on a hidden `Lists` sheet. SKU, name, barcode, category, unit and tax columns are formatted as Text. The import takes an .xlsx file (the `Products` sheet, or the first sheet) as well as a CSV, recognised by its content, not its file name, and checks it exactly like a CSV. Excel numbers are read back as the shortest text that gives the same number, so 2500.55 stays 2500.55 and whole numbers have no ".0". Old .xls files are refused, as is an .xlsx that unpacks to more than 15 MB or has rows past Excel's last row; only 20 columns past the template are read. Numbers of 15 digits or more come back in scientific form, so a long barcode Excel has already rounded is flagged, not imported. Reading uses openpyxl with defusedxml.
- **Why:** A CSV cannot carry dropdowns; Excel drops them on save. Asking users to save the template as CSV again before uploading would be a step they get wrong, so the import reads the workbook they filled in. Text formatting stops Excel turning long barcodes into 6.00123E+12.
- **Rejected:** A CSV template with the allowed values only in the column help (no dropdowns); an .xlsx template with CSV-only upload (an extra save step); refusing new category names in the dropdown (it would undo D18's create-on-import).
- **Date:** 2026-12-10 (M13 follow-up).

## D24. Production deploy, backups and hardening
- **Decision:** `deploy/docker-compose.yml` runs three services: Caddy, gunicorn/Django and Postgres 16. Only Caddy publishes ports. Caddy serves the built SPA, Django's static files and product photos, and proxies `/api` and `/admin`. Every service has `restart: unless-stopped`. The app runs under tini, so a gunicorn crash ends the container and Docker restarts it.
  - **Deploy:** `deploy/deploy.sh <domain>` installs Docker, writes `deploy/.env` with random secrets, migrates and starts the stack. Rerun after `git pull`, it upgrades: it stops the app and takes a local backup before migrating.
  - **Backups:** cron runs `deploy/backup.sh` nightly at 02:00 EAT. It takes a `pg_dump -Fc` and an archive of the photos, copies both off-site with rclone to the `crypt` remote set in `BACKUP_RCLONE_REMOTE`, so they are encrypted before they leave the server, and keeps 30 days on the server and off-site. A backup with no off-site copy fails.
  - **Restore:** backs up the current database, restores in one transaction into a side database, and swaps it in only once the restore succeeds. The restore test restores a fresh backup into a throwaway stack and requires `manage.py reconcile_day` to print the same figures there as on the live system.
  - **Django outside dev:** redirects to HTTPS (except `/api/health`, which the container health check calls over HTTP), sends HSTS for one year without `includeSubDomains` or `preload`, needs `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` from the environment, and logs warnings and errors to stderr.
- **Why:** The VPS provider and the off-site target are still open (OQ-07). rclone covers whichever is chosen without code changes. Stopping the app during migrations means no sale lands on a half-migrated schema, and one store can take a short break outside trading hours. Comparing the restored day with the live one, digest included, proves the same sales came back, not just the same totals. HSTS on subdomains or in browsers' preload lists would bind the owner's whole domain, which is not this system's decision.
- **Rejected:**
  - A cloud-specific backup tool, such as the S3 CLI (it ties the backup to a provider not chosen yet).
  - Running migrations when the app container starts (they would run on every crash restart, with no backup first).
  - `includeSubDomains` and `preload`.
  - Restore tests that only check that `pg_restore` exits 0 (a restore can succeed with the wrong data).
- **Date:** 2026-12-10 (M18).
