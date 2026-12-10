# Retail POS spec (Release 1)

Source: `PRD.md` (Release 1 baseline, 2026-12-08). Decisions: `docs/DECISIONS.md` (D1–D12).

## Goal
A web POS for one retail store in Zanzibar (1–2 tills). Cashiers can sell quickly with a barcode scanner. The owner can reconcile sales, stock and cash every day without a spreadsheet. Every sale, stock movement and cash movement is recorded once, can be traced, and is never edited. The data model is ready for ZRA/TRA fiscalization in Release 2.

## Out of scope for v1
- ZRA VFMS and TRA VFD integration, fiscal receipts, fiscal credit notes, fiscal status report (R2). R1 keeps only the data structure and a `NotConfiguredAdapter`.
- Returns and refunds, credit customers, suppliers and purchase orders, expenses (R2).
- Cash-in/cash-out during a session, register reopening, stock count sessions (R2).
- Weighted-average cost, profit reports, PDF/CSV/XLSX exports (R2).
- Swahili labels on the POS and receipt (FR-064, deferred by user), full Swahili, 58mm receipts (R2).
- Mainland 16% electronic-payment VAT rate (R2).
- Celery and Redis (D3). Uptime monitoring and error tracking (R2).
- Offline mode, multi-branch operation, mobile-money gateways, batch/expiry, scale barcodes, loyalty, cash drawer kick, customer display, analytics (R3+).

## Assumptions
Each one is open until the store or the user confirms it. All are configurable unless noted.
- **Tills and branch (OQ-04):** 1–2 tills and one branch. Every transaction still records its branch.
- **Defaults (OQ-06):**
  - Cashier discount limit 0%; manager has no limit.
  - Register variance threshold TZS 1,000.
  - Negative stock blocked.
  - Idle session timeout 30 minutes.
- **Seeded tax rates.** The owner can edit them. Each rate has an effective date.
  - Zanzibar: standard 15%, special 18%.
  - Mainland: standard 18%, special 18%.
  - Both: zero-rated 0%; exempt and non-VAT carry no VAT.
- **Fiscal tax-code mapping** is seeded with placeholder codes. Release 2 replaces them with the authorities' real codes.
- **Business day:** "same day" and "today" mean the calendar date in Africa/Dar_es_Salaam (EAT).
- **Void cash:** a void needs an open register session on the till where it happens. The cash it pays back counts against that session, even if the original sale was in an earlier, closed session.
- **Units:**
  - Seeded units: piece, kg, litre, box, carton.
  - `allows_fraction` is true for kg and litre only.
  - Whole-number units reject fractional quantities.
- **Money display:** line totals round to whole TZS. The screen shows TZS without decimals. VAT is stored to 2 dp and the receipt shows it to 2 dp.
- **Opening stock** is entered as a stock movement of type `opening`.
- **Hardware:**
  - Barcode scanners act as a keyboard and end each scan with Enter.
  - Receipts print through the browser print dialog on 80mm paper.
  - The actual printer and scanner models are not yet known (OQ-08).
- **Infrastructure:**
  - Code is hosted on GitHub and CI runs on GitHub Actions.
  - The VPS provider and the off-site backup target are not chosen yet (OQ-07).
- **Fiscal receipts until Release 2:** the store keeps issuing official fiscal receipts from its existing device (OQ-01). The POS does not record or integrate with that device in Release 1.
- **Product search:** at least 10,000 products are supported.

## Data model
Postgres; money `numeric(14,2)`, qty `numeric(12,3)`, rate `numeric(6,4)`; timestamps UTC (D6, D7).

- **accounts:**
  - **User:** username, phone (unique, optional), password hash, PIN hash, active, role, per-user permission grants and revokes, `discount_limit_pct`.
  - **Role:** owner, manager, cashier, stock_keeper. Each role has default permissions.
  - **Permission codes:** `price_override`, `discount_above_limit`, `void_sale`, `stock_adjust`, `register_reopen` (reserved for R2), `view_cost_profit`, `manage_users`, `manage_settings`, `manage_products`, `receive_stock`, `view_reports`, `approve`, `resume_held`.
  - **Approval:** single-use token tied to action, requester, approver and payload hash. Records when it was used.
- **store:**
  - **Store:** legal name, trading name, address, phone, TIN, VRN, ZRA registration number, jurisdiction (`ZNZ` or `TZ_MAINLAND`).
  - **Branch:** code, name, belongs to Store.
  - **Setting:** receipt header and footer, Lipa Namba, variance threshold, `allow_negative_stock`.
  - **PaymentMethod:** cash, mobile_money, card or bank_transfer; active flag.
  - **FiscalProviderConfig:** provider, `not_configured` by default.
  - **AuditLog:** actor, approver, action, object type and id, before (JSON), after (JSON), time.
- **catalog:**
  - **Category.**
  - **Unit:** code, `allows_fraction`.
  - **Product:**
    - SKU (unique), name, category, sale unit, purchase unit, conversion factor, active flag.
    - Prices: `retail_price`, `wholesale_price` (nullable), `last_cost`.
    - Stock and tax: `min_stock`, `tax_category`.
  - **Barcode:** unique; belongs to a product. A product can have several.
  - **PriceHistory:** product, field, old value, new value, user, time.
- **tax:**
  - **TaxCategory:** standard, special, zero_rated, exempt or non_vat.
  - **TaxRate:** jurisdiction, category, rate, `effective_from`, `effective_to`.
  - **FiscalTaxCodeMap:** authority (ZRA or TRA), category, code.
- **inventory:**
  - **StockBalance:** product, branch, qty.
  - **StockMovement:** immutable. Fields:
    - product, branch
    - type: `opening`, `receipt`, `sale`, `void`, `adjustment`
    - qty delta, qty before, qty after, reference type and id, user, time
  - **GoodsReceipt:** supplier name, reference, user, time. Its lines hold product, qty in the purchase or sale unit, qty in sale units and unit cost.
  - **StockAdjustment:** reason (damage, expiry, theft or count correction), before qty, after qty, approval.
- **sales:**
  - **SaleCounter:** per branch.
  - **Sale:**
    - Identity and links: number, branch, register session, cashier, `idempotency_key` (unique), request hash.
    - Pricing and status: status (completed or voided), price tier.
    - Buyer: name, TIN or VRN, ID type.
    - Totals: gross, discount, VAT by category (JSON snapshot), total.
    - Fiscal: `fiscal_status`, fiscal receipt number, verification code, QR data, authority response (JSON).
  - **SaleLine:** immutable snapshot of product name, SKU, qty, unit, `allows_fraction`, unit price, cost, line discount, tax category, rate and line total.
  - **Void:** sale, reason, manager, register session, time.
  - **HeldCart:** cart JSON, user, time, resumed time.
- **payments:**
  - **Payment:** immutable. Fields:
    - sale, method, amount applied, tendered, change given
    - reference, recording user, `manually_recorded`, `is_reversal`
- **registers:**
  - **Register:** the till.
  - **RegisterSession:** register, cashier, opening float, open time, close time, expected cash, counted cash, variance, manager note, status (open or closed). Read-only once closed.
  - **ClosingSummary:** a JSON snapshot by tax category and payment method.
- **fiscal:**
  - **FiscalSubmission:** an outbox row with sale or void, adapter, status and payload.

## Working split
- **BE** (backend + infra): Django apps, database, triggers, API, OpenAPI schema, CI, deploy, backups.
- **FE** (frontend): React SPA, screens, print views, frontend tooling. FE owns the frontend architecture: routing, state, components, styling.
- **The contract is `openapi.yaml`.** For each milestone, BE merges the endpoints and schema first. FE builds against the generated client and can mock it until the endpoints land.
- **Shared decisions:** D1 (one address), D2 (session cookie auth), D8 (totals only on the server) and D10 (typed client) are agreed by both sides. Changes are recorded in `docs/DECISIONS.md` (D13).
- **Testing:** BE proves logic with pytest API tests and tries endpoints in Swagger UI (`/api/docs`). FE proves screens with vitest. Playwright e2e tests in each **Check** are joint work.
- **Done:** a milestone is done only when its [BE] part, its [FE] part and its e2e check all pass.
- **Criteria ownership:** each milestone lists what [BE] and [FE] deliver. An acceptance criterion about an API, data, calculation or DB rule is [BE]; one about what a screen shows or how it behaves is [FE].

## Milestones

### M0 – Project setup
**[BE]** `backend/`, dev Postgres in Docker Compose, `.env.example`, pytest/ruff/mypy, `/api/health`, drf-spectacular and the schema-staleness check, GitHub Actions for both sides, and the backend commands in `README.md`.
**[FE]** `frontend/`, Vite/React/TS/Tailwind, vitest/eslint/tsc, the generated API client script, the Playwright smoke test, and the frontend commands in `README.md`.

- Monorepo layout:
  - `backend/` (uv, Django project `config/`, `apps/`)
  - `frontend/` (pnpm, Vite, React, TS, Tailwind)
  - `e2e/` (Playwright)
  - `deploy/`
- `docker-compose.dev.yml` with Postgres 16; `.env.example` with no real secrets.
- Backend tooling: pytest + pytest-django with one passing test, ruff, mypy with django-stubs.
- Frontend tooling: vitest with one passing test, eslint, `tsc --noEmit`.
- Playwright smoke test: the SPA loads and calls `/api/health`.
- drf-spectacular generates `openapi.yaml`. A script regenerates the TS client, and a check fails if the schema is stale.
- GitHub Actions run tests, typecheck, lint and the schema check on every PR, against a Postgres service.
- README run, test, typecheck and lint commands.
- Done when: test, typecheck, lint and run-app each have one command and all pass locally and in CI.

### M1 – Sign-in, users and permissions
**[BE]** Login and logout API, user CRUD, the permission resolver, idle timeout, audit log, and the route-permission test.
**[FE]** Login screen, user management screens, menus hidden by permission, the 28-minute warning, and redirect to login on 401.

**Acceptance criteria**
- Sign-in:
  - Given a seeded owner, when they sign in with username or phone and the right password, then they land on the dashboard shell.
  - Given a wrong password, when they sign in, then they see "Invalid credentials" and no session is created.
- Users:
  - Given the owner, when they create a user with a role, then that user can sign in. The owner can deactivate and reactivate the user.
  - Given a deactivated user, when they try to sign in, then sign-in is refused. Their existing sessions are invalidated within 1 request.
  - Given the owner, when they reset a staff password, then the old password stops working.
- Permissions:
  - Given a cashier, when they call any owner-only API, then the API returns 403. The matching menu items are hidden.
  - Permissions resolve as the role defaults, plus per-user grants, minus per-user revokes. API checks use the same resolver as the screens.
- Idle timeout: given 30 minutes with no requests, when the user acts, then the API returns 401 and the SPA shows the login page. The SPA warns at 28 minutes.
- Audit: user creation, role change, deactivation and password reset each write an AuditLog row with before and after values.
- Passwords are hashed with Django's default hasher. The session cookie is HttpOnly and SameSite=Lax, and Secure outside dev.

**Edge cases** (each needs a test)
- The last active owner cannot be deactivated or demoted.
- Duplicate username or phone → 400 with a field error.
- A CSRF token missing on a POST → 403.
- An API endpoint with no permission declared fails a test that lists every endpoint.

**Out of scope for this milestone:** manager PIN approval (M9), store settings (M2).

**Check:** `backend/apps/accounts/tests/`, a parametrized test over every DRF route asserting its permission, and a Playwright test that signs in, creates a cashier and signs in as that cashier.

### M2 – Store settings, tax tables and jurisdiction
**[BE]** Store, settings and payment-method APIs; tax tables and seeds; `rate_for`; fiscal provider config.
**[FE]** Store profile, receipt, payment methods, tax and jurisdiction settings screens.

**Acceptance criteria**
- Store profile:
  - Given the owner, when they save the store profile with legal and trading name, address, phone, TIN, VRN, ZRA number and jurisdiction, then it persists and shows on reload.
  - The fiscal provider shows "Not configured".
- Given the owner, when they edit the receipt header and footer, Lipa Namba, payment methods (activate or deactivate), cashier discount limit and variance threshold, then the changes persist and are audited.
- Tax tables:
  - Seeded rates exist for both jurisdictions and all five categories.
  - Each category maps to a placeholder ZRA code and a placeholder TRA code.
- Rate lookup:
  - `tax.rate_for(category, jurisdiction, date)` returns the rate effective on that EAT date.
  - Adding a new rate with a future `effective_from` closes the previous rate the day before.
- Jurisdiction: given the store jurisdiction is switched to Mainland, then `rate_for(standard, today)` returns 18%. Under Zanzibar it returns 15%.

**Edge cases**
- Overlapping effective date ranges for the same jurisdiction and category are rejected.
- No rate is effective on a date → a clear error, never a silent 0%.
- A malformed TIN (not 9 digits) is rejected. The VRN format is free text but required when VAT is registered.
- A cashier or stock keeper cannot read or write settings → 403.

**Out of scope:** using rates in a sale (M5), setup checklist (M14).

**Check:** a tax lookup test table that includes boundary dates; Playwright test that saves the profile and switches jurisdiction.

### M3 – Products and price history
**[BE]** Product, category and barcode APIs, price history, the search endpoint and its performance test, and cost hidden from cashiers.
**[FE]** Product list, product form and price history view, plus the shared TZS and DD/MM/YYYY EAT format helpers.

**Acceptance criteria**
- Creating products:
  - Given the owner or stock keeper, when they create a product with name, SKU, optional barcodes, category, unit, cost, retail price, tax category and minimum stock, then it is listed and searchable.
  - SKU is unique. Every barcode is unique across all products.
- Price history:
  - When a selling price or cost changes, then a PriceHistory row records the old value, new value, user and time.
  - The product list shows the current price.
- Deactivation: a deactivated product is hidden from POS search but stays visible in the product list under an "Inactive" filter.
- Search: a name, SKU or barcode search returns results in under 1 s at p95 with 10,000 seeded products, measured by an API test.
- Formatting: money on screen is TZS with no decimals and thousands separators (e.g. `TZS 12,500`). Dates are DD/MM/YYYY in EAT.
- Cost visibility: cashiers never receive `cost` or `last_cost` in API responses.

**Edge cases**
- A duplicate SKU or barcode → 400 naming the clashing product.
- A negative price or cost is rejected. A zero price is allowed only with an explicit confirmation flag.
- A price change after a sale leaves that sale's line snapshot unchanged (asserted again in M6).

**Out of scope:** CSV import (M13), units with conversion (M16), wholesale price (M17).

**Check:** API tests for CRUD and uniqueness; a search performance test; Playwright test that adds a product, edits its price and sees the price history.

### M4 – Stock ledger, opening stock and goods receiving
**[BE]** Inventory service, movement trigger, reconciliation helper, opening stock and receiving APIs, and the stock on hand and movement APIs.
**[FE]** Opening stock, goods receiving, stock on hand and stock movement screens.

**Acceptance criteria**
- Opening stock: given a product, when the owner records opening stock of 50, then the balance is 50 and there is one `opening` movement with before 0 and after 50.
- Goods receiving:
  - Given a stock keeper, when they confirm a goods receipt (supplier name, reference, lines with qty and unit cost), then each product's balance rises by the received quantity.
  - Each line writes one `receipt` movement.
  - Each product's `last_cost` updates to the line's unit cost.
- Immutability: StockMovement rows cannot be updated or deleted. A DB trigger raises an error on UPDATE or DELETE, proven by a raw SQL test.
- Ledger integrity: for every product, balance = sum of its movement deltas. A reconciliation test asserts this after every stock-changing test.
- Stock on hand screen: lists qty, last cost and stock value (qty × last cost). The cost columns show only with `view_cost_profit`.
- Stock movement screen: filters by product, type and date range.

**Edge cases**
- Fractional quantities: a qty of 1.5 for a `piece` product is rejected; 1.255 for a `kg` product is accepted.
- An unconfirmed (draft) receipt does not change stock (BR-008).
- A receipt line with qty ≤ 0 is rejected.

**Out of scope:** adjustments and the low-stock list (M12), carton receiving (M16).

**Check:** inventory service tests, the trigger test and the reconciliation helper; Playwright test that receives goods and sees the balance rise.

### M5 – Register open, POS screen and cart quote
**[BE]** Register session open API, barcode lookup, `/api/cart/quote`, and the VAT unit and property tests.
**[FE]** Open-register screen, POS screen, scan input that keeps focus, cart editing, keyboard shortcuts, and the totals display.

**Acceptance criteria**
- Opening a register:
  - Given a cashier with no open session, when they open the register with a float of TZS 50,000, then a RegisterSession opens.
  - The POS screen is unavailable until a session is open.
- Adding items:
  - Given the POS screen, when a barcode is scanned (keyboard input ending with Enter), then the product is added with qty 1, or its qty goes up by 1 if it is already in the cart.
  - Name or SKU search shows price and available stock per result.
- Editing the cart: the cashier can change a line's qty and remove lines. Keyboard shortcuts exist for search, qty and pay; F-keys are listed on screen.
- Quote:
  - `POST /api/cart/quote` returns line totals, subtotal, VAT by tax category and total due, following D6.
  - The screen shows subtotal, VAT and total before payment.
- VAT example: a Zanzibar store sells 2 × TZS 1,150 (standard). The quote returns total 2,300.00 and VAT 300.00.
- Response time: cart actions and the quote respond in under 1 s at p95 (NFR-001).

**Edge cases**
- An unknown barcode shows a "Not found" message, and the scan input keeps focus.
- One sale mixes zero-rated, exempt and standard lines; VAT is non-zero only on standard.
- Fractional qty on a `kg` line: 0.355 kg × TZS 4,500 = 1,597.50, rounded to a line total of 1,598.
- Hypothesis property: for random carts, total = Σ line totals − discounts. VAT per category = round(gross_c × r / (100 + r), 2).
- A cashier who already has an open session cannot open a second one.

**Out of scope:** completing a sale (M6), discounts (M9), held carts (M15).

**Check:** tests for the quote calculation (unit and property); Playwright test that opens the register, scans 3 items and sees the totals.

### M6 – Complete a cash sale
**[BE]** Checkout service, gap-free numbering, idempotency, sale and payment triggers, the fiscal outbox, and the concurrency and rollback tests.
**[FE]** Pay flow with the idempotency key kept in sessionStorage, double-click protection, change display, and the connection-loss banner with retry.

**Acceptance criteria**
- Completing the sale:
  - Given a cart and an open session, when the cashier pays cash with tendered ≥ total, then one transaction saves the sale, its lines, the payment and one `sale` stock movement per line.
  - The sale gets the next gap-free number (e.g. `ZNZ1-000001`).
  - The screen shows change due.
- Snapshots and fiscal fields:
  - Each sale line snapshots name, price, cost, discount and tax category and rate (BR-005).
  - The sale stores `fiscal_status = not_configured` and writes one FiscalSubmission outbox row through `NotConfiguredAdapter`.
- Duplicate submit:
  - Double-clicking Pay, or retrying the same request, creates exactly one sale (FR-044).
  - The same idempotency key with a different payload returns 409.
- Stock check: when a line's qty exceeds the stock on hand and `allow_negative_stock` is off, then the sale is refused with the product named, and nothing is saved (BR-002, BR-007).
- Immutability: sale lines and payments reject UPDATE and DELETE at the DB level. The only change a sale accepts is status completed → voided, plus its fiscal fields.
- Speed: checkout saves in under 3 s at p95 with a 20-line cart.
- Connection loss: when the API is unreachable, then a banner shows, the cart stays on screen and no sale is completed. Pay is retried with the same idempotency key.

**Edge cases**
- Concurrency test, two tills selling at once:
  - 2 parallel checkouts of the last unit: exactly one succeeds.
  - 50 parallel sales give numbers 1–50 with no gaps and no duplicates.
  - No deadlock.
- A failure injected after the lines are saved leaves no sale, payment, movement or counter increment.
- Tendered < total → refused.
- An empty cart → refused (BR-001).
- A price change after the sale leaves the stored sale and its receipt data unchanged.

**Out of scope:** receipt printing (M7), non-cash payments (M8).

**Check:** `backend/apps/sales/tests/test_checkout*.py`, including real-Postgres concurrency tests; Playwright test of a barcode sale.

### M7 – Receipts
**[BE]** `ReceiptDocument` builder and API, reprint flag, and reprint audit.
**[FE]** 80mm print view, auto print after a sale, the "COPY" reprint, and the visual snapshot test.

**Acceptance criteria**
- Receipt content:
  - Given a completed sale, when the receipt prints, then it is laid out for 80mm paper.
  - It shows store name, address, TIN, VRN, sale number, date and time (EAT, DD/MM/YYYY HH:mm), cashier, items, discounts, VAT by category, total, payments and change.
  - "NOT A FISCAL RECEIPT" appears at the top and the bottom.
- Reprints: a reprint from sales history shows "COPY" and counts as a reprint in the audit log.
- Receipt document:
  - The receipt is built from a `ReceiptDocument` produced by a function separate from checkout.
  - It contains no fiscal verification code, QR code or fiscal marks (BR-010).
- Auto print: the receipt opens the browser print dialog automatically after a sale completes.

**Edge cases**
- A long product name wraps and does not overflow the 80mm width (visual snapshot).
- A sale with a zero-VAT category omits that category's VAT line or shows it as 0.00.

**Out of scope:** Swahili text (R2), printer-specific drivers.

**Check:** ReceiptDocument unit tests; a Playwright screenshot of the print view at 80mm width; a manual print on the store printer, recorded in the PR.

### M8 – Non-cash and split payments
**[BE]** Payment validation for references, overpayment and change-only-from-cash, plus the "manually recorded" flag.
**[FE]** Payment panel with method selection, reference entry, split payments and the remaining balance.

**Acceptance criteria**
- Non-cash payment: given a cart, when the cashier records mobile money (Lipa Namba), card or bank transfer, then a reference is required and the payment is stored with method, reference, amount, user and `manually_recorded = true`.
- Split payment: a cash and mobile-money split saves when the parts cover the total.
  - Cash covers the remainder, and change applies only to cash.
  - Example: total 10,000; mobile money 6,000 (reference `MP123`); cash tendered 5,000. The change is 1,000.
- Methods: only active payment methods are offered.
- Labelling: the receipt and the sales detail screen show non-cash lines as "manually recorded" (BR-009).

**Edge cases**
- Non-cash payments that add up to more than the total are refused, because change is cash only.
- A non-cash payment with no reference is refused.
- Splitting across 3 methods works.

**Out of scope:** gateway confirmation (R3).

**Check:** payment service tests; Playwright test of a split payment.

### M9 – Discounts, price override and manager PIN approval
**[BE]** Approvals API, PIN hashing and lockout, discount and override rules in the quote and checkout, and the audit entries.
**[FE]** Discount and price-override controls, the manager PIN prompt, refusal messages that name the approval needed, and PIN setup.

**Acceptance criteria**
- Approval flow:
  - A cashier with a 0% limit applies a 10% item discount. The action is blocked with "Manager approval needed: discount above limit" and a PIN prompt.
  - When a manager enters a valid PIN, then the server issues a single-use approval token. The discount applies, and the audit log records the cashier, the manager, before and after values, and the reason.
- Discounts:
  - Item discounts and a sale-level discount both work. The sale discount is spread pro rata across lines (D6).
  - VAT is recalculated from the discounted totals.
- Price override needs the `price_override` permission or an approval, plus a reason, and is audited.
- Approval token rules:
  - The token is bound to the action and the payload hash.
  - Reusing it, or using it for a different discount, → 403.
- PIN lockout: after 5 wrong PINs in 5 minutes for one manager, that manager's PIN is locked for 15 minutes.
- Owners and managers can set their own PIN. The owner can reset anyone's PIN.

**Edge cases**
- A discount larger than the line total is refused.
- A manager approving a discount on their own sale needs no PIN, but the discount is still audited.
- A PIN from a user without the `approve` permission is refused.

**Out of scope:** void (M10), stock adjustment approvals (M12).

**Check:** approval and discount tests; Playwright test of the discount approval flow.

### M10 – Buyer details, sales history and void
**[BE]** Buyer fields, the sales history API with filters, the void service, and reversal payments.
**[FE]** Buyer details form, sales history screen, the void dialog with reason and PIN, and status labels shown as text.

**Acceptance criteria**
- Buyer details: before payment, a sale can record the buyer's name, TIN or VRN and ID type. They appear on the receipt and the sale record. All fields are optional (NFR-009).
- Sales history:
  - Filters: date range, cashier, sale number, status and amount range.
  - Cashiers see only their own sales.
- Voiding a sale:
  - Given a same-day completed sale, when a manager voids it with a reason, then:
    - one transaction writes a Void record and a `void` stock movement for each line, so stock returns;
    - reversal payments are written; cash reversals link to the void-er's active session;
    - the sale status becomes Voided.
  - A voided sale stays visible, with its status shown as text.
- Who can void: cashiers need a manager PIN to void; managers with `void_sale` do not.

**Edge cases**
- Voiding a sale from an earlier EAT day → refused.
- Voiding twice → refused (409).
- A void with no open register session → refused, with a message to open the register.
- After a void, the stock ledger still reconciles.

**Out of scope:** partial returns and refunds (R2).

**Check:** void service tests, including the reconciliation check; Playwright test of the void flow.

### M11 – Register close, X-report and closing summary
**[BE]** X-report and close calculations, the closed-session trigger, ClosingSummary, and the session history API.
**[FE]** X-report screen, close screen with count entry and variance, the note and PIN prompt, closing summary print, and session history.

**Acceptance criteria**
- X-report: during a session it shows the opening float, cash received, change given, cash voided, expected cash, totals by payment method and sale count. The session stays open.
- Expected cash: on close, expected cash = float + cash received − change given − cash voided.
  - The cashier enters the counted cash and sees expected, counted and variance.
  - Example: float 50,000; cash received 120,000; change 8,000; cash voided 2,000 → expected 160,000. Counted 159,500 gives a variance of −500.
- Variance threshold: a |variance| above the threshold (default 1,000) needs a manager's PIN and a note before close.
- Closing the session:
  - The closed session becomes read-only, enforced by a DB trigger.
  - A ClosingSummary snapshot by tax category and payment method is saved and printed (80mm).
  - Closed sessions are listed in session history.

**Edge cases**
- Selling against a closed session → refused.
- Closing with no sales → expected = float.
- A void paid back in this session for a sale from an earlier session counts in this session's cash voided.
- A variance exactly at the threshold needs no note.

**Out of scope:** cash in/out and reopening (R2).

**Check:** register calculation tests (table of cases); the trigger test; Playwright test that opens, sells, closes and prints.

### M12 – Stock adjustments and low stock
**[BE]** Adjustment service with approval, the low-stock API, and the audited negative-stock override.
**[FE]** Adjustment screen with PIN, the low-stock list, and the override setting.

**Acceptance criteria**
- Adjustments:
  - A stock keeper records an adjustment: product, new counted qty or delta, and a reason (damage, expiry, theft, count correction).
  - It needs a manager's PIN.
  - On approval, an `adjustment` movement with before and after qty is written and the change is audited.
- Low-stock list: products at or below `min_stock` are listed (FR-026), active products only.
- Negative-stock override (FR-025):
  - The owner can turn on `allow_negative_stock`; the change is audited.
  - While it is on, a sale that drives stock negative succeeds and writes an audit entry naming the product and the resulting qty.

**Edge cases**
- An adjustment with no reason → refused.
- An adjustment that would make stock negative → refused.
- A product with `min_stock` 0 and qty 0 is listed as low.

**Out of scope:** stock count sessions (R2).

**Check:** adjustment tests with the reconciliation check; Playwright test of an adjustment with approval.

### M13 – Product CSV import
**[BE]** CSV template, the preview and confirm endpoints, row validation, and the performance test.
**[FE]** Template download, upload, preview with per-row errors, and confirm.

**Acceptance criteria**
- The template: a documented CSV template (columns, required fields, examples) can be downloaded from the import screen.
- Upload and preview: given a CSV upload, when it is previewed, then valid rows and per-row errors are shown, giving the row number, column and message. Nothing is saved until the user confirms.
- Saving:
  - On confirm, the valid rows are created in one transaction. Rows that have errors are skipped and listed.
  - Optional `opening_qty` writes `opening` movements.
- Size: a 5,000-row file previews in under 10 s.

**Edge cases**
- Duplicate barcodes or SKUs within the file, or against existing products, are flagged per row.
- Bad tax categories or units, non-numeric prices, and fractional qty for a whole-number unit are flagged.
- A UTF-8 BOM and CRLF line endings are accepted.

**Out of scope:** XLSX import. (Since added, with an .xlsx template that has dropdowns: D23.)

**Check:** importer tests with fixture CSVs; Playwright test of upload, preview and confirm.

### M14 – Dashboard, reports and setup checklist
**[BE]** Report and dashboard queries, the consistency tests, and the setup checklist API.
**[FE]** Dashboard, report screens with filters, and the setup checklist.

**Acceptance criteria**
- Dashboard: today's (EAT) gross and net sales, transaction count, payment mix, top 10 products by qty and by value, and the low-stock count.
- Reports, filtered by date range and, where relevant, by cashier: daily sales summary, sales detail, payment summary, stock on hand, stock movement and register sessions.
- Report definitions: gross and net sales follow the PRD calculation definitions.
- Consistency:
  - The daily summary total equals the sum of the sales detail for the same filters.
  - The dashboard equals the daily summary for today.
  - Both are asserted by tests on seeded data.
- Access: cost and stock-value columns are shown only with `view_cost_profit`. Stock keepers see no financial reports.
- Setup checklist: the owner sees which pre-live steps are done or missing — store profile, tax rates, payment methods, at least one product, users created, a register exists.

**Edge cases**
- Voided sales appear in sales detail as Voided and are excluded from net sales.
- A sale at 01:30 EAT on 09/12 (22:30 UTC on 08/12) counts on 09/12.
- Empty date ranges return zeros, not errors.

**Out of scope:** exports and profit reports (R2).

**Check:** reports tests with a fixed seeded day; Playwright test of the dashboard.

### M15 – Held sales
**[BE]** Held cart API, single-resume locking, and re-quote on resume.
**[FE]** Hold shortcut, the held list, and resume with notices for dropped lines.

**Acceptance criteria**
- Holding: the cashier holds the current cart, and the cart clears.
- Resuming:
  - The held cart shows in the held list with its time and item count.
  - Resuming it restores the lines and re-quotes them at current prices and rates.
  - Users with `resume_held` resume any held cart. Cashiers resume their own.
- Held carts never change stock.

**Edge cases**
- Resuming a cart whose product has been deactivated drops that line with a notice.
- A cart can be resumed only once, so concurrent resumes give one winner.
- Held carts older than the EAT day stay listed and can be deleted by a manager.

**Out of scope:** —

**Check:** held cart tests; Playwright test of hold and resume.

### M16 – Carton → piece unit conversion
**[BE]** Conversion fields, receiving in purchase units, and per-piece cost.
**[FE]** Product form conversion fields and unit choice on the receiving screen.

**Acceptance criteria**
- A product can have a purchase unit and a conversion factor, for example 1 carton = 24 pieces.
- Receiving 3 cartons raises the piece balance by 72. The movement records the qty in sale units and keeps the purchase-unit qty for reference.
- Unit cost per carton is converted to `last_cost` per piece (per-carton cost ÷ factor, 2 dp).

**Edge cases**
- A conversion factor ≤ 0, or a fractional factor for whole-number units → refused.
- Changing the factor does not alter past receipts.

**Out of scope:** selling by carton.

**Check:** conversion tests; Playwright test of receiving cartons.

### M17 – Retail / wholesale price tiers
**[BE]** Wholesale price, tier-aware quote and checkout, and a recheck of the discount limit on tier change.
**[FE]** Tier switch on the POS screen, with a notice when the price falls back to retail.

**Acceptance criteria**
- A product can have a wholesale price.
- The cashier switches the sale's tier between retail and wholesale; the lines re-quote at that tier's price.
- The tier is stored on the sale, and each line snapshots the price it used.
- A product without a wholesale price falls back to retail, and the screen says so.

**Edge cases**
- Switching tiers after a discount was applied re-checks the discount limit.
- A wholesale price change is recorded in price history.

**Out of scope:** customer-specific pricing.

**Check:** tier tests; Playwright test of a wholesale sale.

### M18 – Deploy, backup and hardening
**[BE]** Production Compose, Caddy, backups and restore test, security settings, and the performance test.
**[FE]** Production build served by Caddy, full e2e on Chromium, and the manual Edge run.

**Acceptance criteria**
- Production stack: `deploy/docker-compose.yml` runs Caddy with auto HTTPS, gunicorn/Django and Postgres. One command deploys to a fresh Ubuntu VPS, documented in `deploy/README.md`.
- Backups:
  - A nightly cron job runs `pg_dump` and copies the dump off-site, keeping 30 days.
  - The restore runbook is tested once: restore into a test environment, then the day's sales reconcile with the daily summary report.
- Security: HTTP redirects to HTTPS. HSTS is set and `DEBUG=False`. Secrets come from env. Django `check --deploy` passes.
- Browsers: Playwright runs the full e2e suite on Chromium. The suite is run once by hand on Edge on Windows.
- Performance: an API test with 10,000 products and 20,000 sales confirms NFR-001 (search and cart under 1 s at p95, checkout under 3 s at p95).
- Release check: the `production-readiness` skill passes on the whole Release 1.

**Edge cases**
- A restore into an empty database works without manual steps.
- The app container restarts on crash; the restart policy is tested.

**Out of scope:** uptime monitoring and error tracking (R2).

**Check:** a deploy runbook executed on a staging VPS; restore test notes in the PR; performance test output.

## Requirement → milestone map
| PRD requirement | Milestone |
| --- | --- |
| FR-001 Sign in, password reset | M1 |
| FR-002 Create/deactivate users, roles | M1 |
| FR-003 Permissions on screens and API | M1 (each later milestone adds its endpoints to the route-permission test) |
| FR-004 Manager PIN approval | M9 (used in M10, M11, M12) |
| FR-005 Store profile | M2 |
| FR-006 Receipt, payment methods, Lipa Namba, tax categories, limits, threshold | M2 |
| FR-007 Audit log | M1 (infrastructure), extended in M2–M12 |
| FR-010 Product CRUD, activate | M3 |
| FR-011 Unique SKU and barcode | M3 |
| FR-012 Product fields | M3 |
| FR-013 CSV import | M13 |
| FR-014 Price history | M3 |
| FR-015 Purchase/sale unit conversion | M16 |
| FR-016 Retail/wholesale tier | M17 |
| FR-020 Stock balance | M4 |
| FR-021 Immutable movements | M4 |
| FR-022 Sales and voids change stock | M6, M10 |
| FR-023 Goods receiving | M4 |
| FR-024 Adjustments with reason | M12 |
| FR-025 Negative stock block / audited override | M6 (block), M12 (override) |
| FR-026 Low-stock list | M12 |
| FR-030 Scan or search | M5 |
| FR-031 Change qty, remove lines | M5 |
| FR-032 Decimal-safe VAT-inclusive totals | M5 |
| FR-033 Discounts within limit / approval | M9 |
| FR-034 Price override | M9 |
| FR-035 Unique sequential sale number | M6 |
| FR-036 Buyer name, TIN/VRN | M10 |
| FR-037 No edit/delete; void reversal | M6 (triggers), M10 |
| FR-038 Sales history search | M10 |
| FR-039 Held carts | M15 |
| FR-040 Payment methods | M6 (cash), M8 |
| FR-041 Split payment | M8 |
| FR-042 Non-cash manual record | M8 |
| FR-043 Change due | M6 |
| FR-044 Idempotency key | M6 |
| FR-050 Open session with float | M5 |
| FR-051 Cash sales/voids link to session | M6, M10 |
| FR-052 X-report | M11 |
| FR-053 Expected, counted, variance | M11 |
| FR-054 Variance note | M11 |
| FR-055 Closed session read-only | M11 |
| FR-060 80mm receipt content | M7 |
| FR-061 "Not a fiscal receipt", "COPY" | M7 |
| FR-062 Dashboard | M14 |
| FR-063 Reports | M14 |
| FR-064 Swahili labels | Out of scope (deferred to R2) |
| FR-065 DD/MM/YYYY EAT, UTC storage | M3 (helpers), M7, M14 |
| BR-001 ≥1 item, unique number | M6 |
| BR-002 Atomic sale | M6 |
| BR-003 No edit/delete of completed records | M4, M6, M11 |
| BR-004 Corrections via void/adjustment with reason | M10, M12 |
| BR-005 Line snapshots | M6 |
| BR-006 Rates effective on sale date | M2, M5 |
| BR-007 Negative stock blocked | M6 |
| BR-008 Receive only confirmed qty | M4 |
| BR-009 Manual reference is not settlement proof | M8 |
| BR-010 Internal receipt never fiscal | M7 |
| BR-011 Fiscal route from jurisdiction setting | M2, M6 (adapter selection) |
| Fiscal-ready 1 (settings, provider) | M2 |
| Fiscal-ready 2 (tax category + code mapping) | M2, M3 |
| Fiscal-ready 3 (buyer details) | M10 |
| Fiscal-ready 4 (fiscal_status) | M6 |
| Fiscal-ready 5 (fiscal receipt fields) | M6 |
| Fiscal-ready 6 (adapter seam) | M6, M7 |
| Fiscal-ready 7 (no fiscal marks) | M7 |
| Fiscal-ready 8 (closing summary by tax/payment) | M11 |
| Journey: store setup + checklist | M1, M2, M3, M4, M13, M14 |
| NFR-001 Performance | M3, M5, M6, M18 |
| NFR-002 Decimal money | M0 (lint rule against float for money), M5 |
| NFR-003 HTTPS, hashing, timeout, RBAC | M1, M18 |
| NFR-004 Audit | M1–M12 |
| NFR-005 Daily backup + restore test | M18 |
| NFR-006 99% business-hours availability | M18 (restart policy); monitoring R2 |
| NFR-007 Chrome/Edge, scanner, printer | M5, M7, M18 |
| NFR-008 TZS formatting, EAT | M3 |
| NFR-009 Personal data minimised | M10 (optional buyer fields); PDPC registration R2 |
| NFR-010 Modular code, API docs, tests | M0 (OpenAPI), every milestone |
| UX: connection-loss banner | M6 |
| UX: keyboard shortcuts | M5 (hold shortcut M15, discount M9) |
| Acceptance: Backup scenario | M18 |
