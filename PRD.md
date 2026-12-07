# Retail POS — Product Requirements Document (Release 1)

Dec 8, 2026 · @issa

## Document control and executive summary

Release 1 delivers a web-based point-of-sale for a single retail store in Zanzibar, covering checkout, stock, cash control and daily reporting. Its data model is ready for ZRA (Zanzibar) and TRA (Mainland) fiscalization, and the fiscal integration follows in Release 2.

| Item | Detail |
| --- | --- |
| Product | Retail POS (working name) |
| Document version | 1.0, Release 1 baseline |
| Status | Draft for internal review |
| Customer | Single retail store (mini-market / supermarket), name to be confirmed |
| Location | Zanzibar; Mainland Tanzania supported by configuration |
| Tax authorities | Zanzibar Revenue Authority (ZRA), primary; Tanzania Revenue Authority (TRA), supported |
| Currency and time | TZS; Africa/Dar\_es\_Salaam (EAT, UTC+3) |
| Languages | English and Swahili on the POS screen; full Swahili in Release 2 |
| Deployment | Single-store installation, hosted web application |
| Owner | Product owner, to be assigned |

### Executive summary

The store currently relies on manual sales records, stock cards and end-of-day cash counts. Release 1 replaces these with one system where every sale, stock movement and cash movement is recorded once and can be traced.

The product promise is simple: the owner can trust the sales, stock and cash figures the system shows. Completed transactions are never edited or deleted; corrections are made through reversals and adjustments.

Release 1 issues internal receipts marked "Not a fiscal receipt". Until the ZRA/TRA integration in Release 2 is live, the store continues to issue official fiscal receipts from its existing approved fiscal device or system.

### Release overview

- **Release 1 (this document):** core POS, products, inventory, payments, cash register, dashboard, essential reports, fiscal-ready data model for ZRA and TRA.
- **Release 2:** ZRA VFMS and TRA VFD integration, returns, credit customers, suppliers and purchasing, expenses, full Swahili, report exports.
- **Release 3 and later:** offline mode, multi-branch, mobile-money gateway integration, advanced inventory and analytics.

## Goals, success measures, users and roles

Release 1 succeeds when a cashier can sell quickly without training overhead and the owner can reconcile sales, stock and cash at the end of each day without a spreadsheet.

### Goals

1. Fast, reliable barcode-assisted checkout.
2. Stock balances that trace to every sale, receipt of goods and adjustment.
3. Clear register opening, closing and cash variance.
4. Daily sales, payment and stock visibility for the owner.
5. A data model that accepts ZRA and TRA fiscalization without rework.

### Success measures

| Measure | Target |
| --- | --- |
| Checkout speed | A 1–5 item cash sale completes in under 60 seconds for a trained cashier |
| Checkout reliability | No partial or duplicated sales; every failure shows a clear, recoverable message |
| Stock traceability | 100% of stock changes have a stock movement record |
| Cash reconciliation | Expected cash, counted cash and variance shown at every register close |
| Report consistency | Dashboard and reports match underlying transactions for the same filters |
| Fiscal readiness | Every sale stores the tax codes, taxpayer identifiers and fiscal status fields needed by ZRA and TRA |

### Users and default permissions

| Role | Main tasks | Default access |
| --- | --- | --- |
| Owner | Configure the store, manage users, review performance | Everything, including settings and user management |
| Manager | Supervise daily operations, approve exceptions | All operations; approves discounts, voids, price overrides, stock adjustments and register variance |
| Cashier | Sell, take payment, print receipts | POS, own register session, own sales history; no cost or profit data |
| Stock keeper | Maintain products and stock | Products, receiving and stock adjustments (adjustments need manager approval); no financial reports |

Sensitive actions are controlled by individual permissions, not only by role: price override, discount above limit, void, stock adjustment, register reopening and access to cost/profit reports.

## Release 1 scope and assumptions

Release 1 covers the daily operating loop of the store: set up products, sell, take payment, control cash and stock, and review the day.

### In scope

| Module | Release 1 capability | Priority |
| --- | --- | --- |
| Access | Login, four roles, action-level permissions, basic audit log | Must |
| Store settings | Store profile, jurisdiction (Zanzibar / Mainland), TIN, VRN and ZRA/TRA registration numbers, receipt header, payment methods, tax categories | Must |
| Products | Name, SKU, barcode, category, unit, cost, selling price, tax code, minimum stock, active flag; CSV import | Must |
| Inventory | Stock balance, immutable stock movement ledger, goods receiving, adjustments with reason, low-stock list | Must |
| POS checkout | Scan or search, cart, quantity edit, item and sale discounts, walk-in customer, VAT-inclusive totals, unique sale number | Must |
| Voids | Same-day void of a completed sale by a manager, recorded as a reversal | Must |
| Payments | Cash with change due, mobile money / Lipa Namba, card and bank transfer recorded manually with reference; split payment | Must |
| Cash register | Opening float, closing count, expected cash, variance, read-only closed session, X-report | Must |
| Receipts | 80mm thermal receipt from the browser, marked "Not a fiscal receipt"; reprint marked "COPY" | Must |
| Dashboard and reports | Today's sales, payment mix, top products, low stock; daily sales summary, sales detail, payment summary, stock on hand, stock movement, register report | Must |
| Held sales | Park a cart and resume it later | Should |
| Unit conversion | Receive by carton, sell by piece | Should |
| Price tiers | Retail and wholesale price per product | Should |
| Swahili | Swahili labels on the POS and receipt | Should |

### Assumptions

- One store, one or two tills, one active branch; branch is still recorded on transactions for later expansion.
- The store is in Zanzibar and registered with ZRA for VAT; it may also hold TRA obligations (see the tax section).
- Shelf prices are VAT-inclusive; the system shows the VAT portion on the receipt.
- Most goods are barcoded; loose goods sold by weight are entered manually by quantity in kg.
- A stable internet connection is available at the tills.
- Hardware: USB keyboard-emulation barcode scanner, 80mm thermal printer, desktop or laptop browser.
- The store keeps its existing approved fiscal device or system for official receipts until Release 2.

### Out of scope for Release 1

Everything listed in the roadmap section, including fiscal integration, returns, credit sales, purchasing, expenses, offline mode and multi-branch.

## Tax jurisdiction and fiscalization readiness (ZRA and TRA)

The store operates in Zanzibar, so its VAT and fiscal receipts fall under ZRA, while TRA remains relevant for Union taxes and for any Mainland operation. Release 1 stores everything both authorities need; Release 2 connects to them.

### How the two authorities apply

| Area | Zanzibar (ZRA) | Mainland Tanzania (TRA) |
| --- | --- | --- |
| Applies to this store | Primary: VAT and fiscal receipts for sales made in Zanzibar | Union taxes administered by TRA (scope to be confirmed by the store's tax advisor); full applicability if a Mainland branch opens |
| Standard VAT rate | 15%; 18% on banking, postal, telecom, insurance and digital services | 18%; a reduced 16% B2C rate for qualifying electronic payments, pending Commissioner General guidance |
| Fiscal system | Virtual Fiscal Management System (VFMS); 2026 amendment to the VFMS Regulations to be reviewed | Electronic Fiscal Device Management System (EFDMS) through an approved Virtual Fiscal Device (VFD) supplier |
| Taxpayer identifiers | ZRA registration number, VRN | TIN, VRN |
| Release 1 | Data model and settings ready | Data model and settings ready |
| Release 2 | VFMS integration and acceptance testing | VFD integration and acceptance testing |

Tax rates are never hard-coded. They live in configurable tax tables per jurisdiction, with effective dates, and every sale stores a snapshot of the rates it used.

### Fiscal-ready requirements in Release 1

1. Store settings hold the jurisdiction, TIN, VRN, ZRA registration number and the fiscal provider (initially "Not configured").
2. Every product carries an internal tax category (standard, special, zero-rated, exempt, non-VAT), mapped to each authority's fiscal tax code in a mapping table.
3. A sale can capture the buyer's name, TIN or VRN and ID type for business customers.
4. Every sale has a `fiscal_status` field: not required, not configured, pending, submitted, accepted, rejected, reconciliation required. Release 1 sets "not configured".
5. Sale records keep space for the fiscal receipt number, verification code, QR data and the authority's response.
6. Checkout logic is separate from receipt rendering, so a fiscal adapter can be added for ZRA and for TRA without changing checkout.
7. Internal receipts are always marked "Not a fiscal receipt" and never imitate fiscal marks or verification codes.
8. A daily closing summary (sales by tax category, by payment method) is produced at register close, ready to feed a fiscal Z-report later.

### Interim operating procedure

Until Release 2, the cashier issues the official fiscal receipt from the store's existing approved device or system for each sale where one is required. The store's tax advisor confirms this procedure before go-live.

Sources: [PwC Tanzania – Other taxes (Zanzibar VAT)](https://taxsummaries.pwc.com/tanzania/corporate/other-taxes) · [PwC Tanzania – Other taxes (Mainland VAT)](https://taxsummaries.pwc.com/Tanzania/Corporate/Other-taxes) · [TRA – EFD/VFD suppliers](https://www.tra.go.tz/page/efd-vfd-suppliers) · [ZRA – Acts and regulations](https://www.zanrevenue.org/resources/list/acts-and-regulations)

## Core user journeys

Five journeys make up a normal store day; each must work end to end before Release 1 ships.

### Store setup

1. Owner signs in and completes the store profile: legal and trading name, address, phone, TIN, VRN, ZRA registration number, jurisdiction.
2. Owner sets receipt header and footer, payment methods (including the store's Lipa Namba), tax categories and rates.
3. Owner imports products from the CSV template or adds them one by one, then records opening stock.
4. Owner creates staff accounts and assigns roles.
5. A setup checklist confirms everything needed before the first live sale.

### Normal sale

1. Cashier opens the register and enters the opening float.
2. Cashier scans barcodes or searches by name or SKU; price and available stock show for each item.
3. Cashier edits quantities; a discount above the cashier's limit needs a manager's approval.
4. The system shows subtotal, discount, VAT and total due.
5. Cashier records one or more payments; for mobile money or card, the reference is entered.
6. The system checks that payments cover the total, then saves the sale, items, payments and stock movements in one transaction.
7. The receipt prints and the screen shows change due.

### Void

1. Manager finds a same-day completed sale and chooses Void, with a reason.
2. The system creates a reversal: stock goes back, payments are reversed, and the original sale is marked Voided, not deleted.

### Receiving stock

1. Stock keeper selects or types the supplier name and delivery reference.
2. Stock keeper scans or adds products with quantities and unit cost (by carton or by piece).
3. On confirmation, stock increases through stock movements and the product's last cost updates.

### Register close

1. Cashier requests close; the system calculates expected cash from the float, cash sales, change given and voids.
2. Cashier enters the counted cash.
3. The system shows expected, counted and variance; a variance above the set threshold needs a manager's note.
4. The session closes, becomes read-only, and the closing summary prints.

## Functional requirements

Release 1 has 48 functional requirements; "Must" items block release, "Should" items ship if they pass acceptance testing.

### Access and store settings

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-001 | Users sign in with phone number or username and password; the owner can reset staff passwords. | Must |
| FR-002 | The owner creates, deactivates and reactivates users and assigns roles. | Must |
| FR-003 | Permissions are enforced on both screens and API requests. | Must |
| FR-004 | Sensitive actions (price override, discount above limit, void, stock adjustment, register reopen) can require manager approval by PIN at the till. | Must |
| FR-005 | The store profile holds legal and trading name, address, phone, TIN, VRN, ZRA registration number and jurisdiction (Zanzibar or Mainland). | Must |
| FR-006 | Settings hold receipt header/footer, payment methods, Lipa Namba, tax categories, discount limits and variance threshold. | Must |
| FR-007 | The audit log records actor, action, record, time and before/after values for sensitive actions. | Must |

### Products

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-010 | Authorized users create, edit, activate and deactivate products. | Must |
| FR-011 | Each product has a unique SKU and an optional unique barcode. | Must |
| FR-012 | Product fields: name, category, unit (piece, kg, litre, box, carton), cost, selling price, tax category, minimum stock. | Must |
| FR-013 | Products import from a documented CSV template with row-level error messages. | Must |
| FR-014 | A price change is recorded in price history and never alters past sales. | Must |
| FR-015 | A product can have a purchase unit and a sale unit with a conversion factor (for example 1 carton = 24 pieces). | Should |
| FR-016 | A product can have a retail and a wholesale price; the cashier selects the tier per sale. | Should |

### Inventory

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-020 | The system keeps a stock balance per product. | Must |
| FR-021 | Every stock change creates an immutable movement: type, reference, quantity, user, time. | Must |
| FR-022 | Sales and voids change stock automatically. | Must |
| FR-023 | Goods receiving records supplier name, reference, products, quantities and unit cost, and increases stock. | Must |
| FR-024 | Stock adjustments need a reason (damage, expiry, theft, count correction) and record before/after quantities. | Must |
| FR-025 | Checkout blocks a sale that would make stock negative, unless the owner enables an audited override. | Must |
| FR-026 | A low-stock list shows products at or below minimum stock. | Must |

### Checkout

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-030 | Cashiers add items by barcode scan or by name/SKU search. | Must |
| FR-031 | Cashiers change quantities and remove lines before payment. | Must |
| FR-032 | Totals use decimal-safe arithmetic, VAT-inclusive prices and the jurisdiction's active tax rates. | Must |
| FR-033 | Item and sale discounts are allowed within the user's limit; above it, manager approval is required. | Must |
| FR-034 | Price override at the till requires the override permission and a reason. | Must |
| FR-035 | Each sale gets a unique sequential sale number. | Must |
| FR-036 | A sale can record buyer name and TIN/VRN for business customers. | Must |
| FR-037 | A completed sale is never deleted or edited; same-day voids create a linked reversal. | Must |
| FR-038 | Sales history is searchable by date, cashier, sale number, status and amount. | Must |
| FR-039 | A cart can be held and resumed by an authorized user. | Should |

### Payments

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-040 | Payment methods: cash, mobile money / Lipa Namba, card, bank transfer. | Must |
| FR-041 | A sale can be paid by more than one method. | Must |
| FR-042 | Non-cash payments store method, reference number, amount and recording user, labelled "manually recorded". | Must |
| FR-043 | Change due is shown for cash tendered above the amount payable. | Must |
| FR-044 | A unique request key prevents the same sale or payment being saved twice. | Must |

### Cash register

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-050 | A cashier opens a register session with an opening float. | Must |
| FR-051 | Cash sales and cash voids link to the active session. | Must |
| FR-052 | An X-report shows running totals without closing the session. | Must |
| FR-053 | Closing calculates expected cash, takes the counted cash and shows variance. | Must |
| FR-054 | Variance above the threshold requires a manager's note. | Must |
| FR-055 | A closed session is read-only. | Must |

### Receipts, dashboard and reports

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-060 | 80mm receipt with store details, TIN/VRN, sale number, date/time, cashier, items, discounts, VAT by category, total, payments and change. | Must |
| FR-061 | Every internal receipt shows "Not a fiscal receipt"; reprints show "COPY". | Must |
| FR-062 | The dashboard shows today's sales, transaction count, payment mix, top products and low stock. | Must |
| FR-063 | Reports: daily sales summary, sales detail, payment summary, stock on hand, stock movement, register sessions. | Must |
| FR-064 | Receipt and POS labels available in Swahili. | Should |
| FR-065 | Dates shown as DD/MM/YYYY in EAT; timestamps stored in UTC. | Must |

## Business rules and non-functional requirements

The rules below protect the integrity of money and stock; they apply to every screen and API.

### Business rules

| ID | Rule |
| --- | --- |
| BR-001 | A completed sale has at least one item and a unique sale number. |
| BR-002 | Sale, items, payments and stock movements are saved in one atomic transaction; a failed sale changes nothing. |
| BR-003 | Completed sales, payments, stock movements and closed register sessions are never deleted or edited. |
| BR-004 | Corrections use a void/reversal or a stock adjustment, each with a reason and user. |
| BR-005 | Each sale line snapshots product name, price, cost, discount and tax category/rate at the time of sale. |
| BR-006 | Tax uses the rates effective for the store's jurisdiction on the sale date. |
| BR-007 | Negative stock is blocked by default. |
| BR-008 | Goods receiving increases stock only for quantities confirmed as received. |
| BR-009 | A manually recorded mobile-money or card reference is a record, not proof of settlement. |
| BR-010 | An internal receipt is never presented as a fiscal receipt. |
| BR-011 | The fiscal route follows the store's registered jurisdiction setting, never the device's location. |

### Calculation definitions

- **Gross sales:** sum of completed sale lines before voids, VAT-inclusive.
- **Net sales:** gross sales less voids and discounts; VAT shown separately.
- **Expected cash:** opening float + cash received − change given − cash voided.
- **Stock value:** quantity on hand × last cost in Release 1 (weighted average in Release 2).

### Non-functional requirements

| ID | Area | Requirement |
| --- | --- | --- |
| NFR-001 | Performance | Product search and cart actions respond within 1 second; checkout saves within 3 seconds |
| NFR-002 | Integrity | Money stored as decimal types; no floating-point arithmetic for amounts |
| NFR-003 | Security | HTTPS, hashed passwords, session timeout after 30 minutes idle, role-based access on every API |
| NFR-004 | Audit | Sensitive actions logged with actor, time and before/after values |
| NFR-005 | Backup | Automated daily database backup, with one restore test before go-live |
| NFR-006 | Availability | Business hours availability target of 99%; planned maintenance outside trading hours |
| NFR-007 | Compatibility | Current Chrome and Edge on Windows; tested with the store's scanner and printer |
| NFR-008 | Localization | TZS formatting with no decimals on screen, EAT time, English and Swahili labels |
| NFR-009 | Privacy | Customer and staff personal data collected only where needed; handled in line with the Personal Data Protection Act, 2022 |
| NFR-010 | Maintainability | Modular code, documented API, automated tests for sales, stock and register calculations |

## Data model, user experience and acceptance criteria

The data model already includes the branch, fiscal and tax-mapping entities later releases need, so they add features without migrating history.

### Core entities

| Domain | Entities |
| --- | --- |
| Store and access | Store, branch, user, role, permission, setting, audit log |
| Catalogue | Product, category, unit, unit conversion, price tier, price history, barcode |
| Tax | Tax category, tax rate (per jurisdiction, with effective dates), fiscal tax-code mapping |
| Inventory | Stock balance, stock movement, goods receipt, goods receipt line, stock adjustment |
| Sales | Sale, sale line, held cart, void, buyer details |
| Payments | Payment, payment method, payment reference |
| Cash | Register, register session, closing count |
| Fiscal (structure only) | Fiscal provider configuration, fiscal submission, fiscal receipt data |

### User experience

- The POS screen shows search/scan, cart, total and Pay without leaving the page.
- Keyboard-first: the scanner works as keyboard input, with shortcuts for search, quantity, discount, pay and hold.
- Large touch-friendly buttons for tablets; desktop is the primary cashier device.
- Clear status labels: Completed, Voided, Held; fiscal status shown as text, never by colour alone.
- VAT and discounts are visible before payment is confirmed.
- Permission refusals explain which approval is needed and offer the manager PIN.
- Connection loss shows a clear banner and keeps the cart on screen; no sale completes offline.

### Acceptance criteria

| Scenario | Pass condition |
| --- | --- |
| Store setup | Profile with jurisdiction, TIN, VRN and ZRA number saved; products imported; users created |
| Barcode sale | Scanned product shows correct price; sale, payment, stock movement and receipt created once |
| Split payment | Cash plus mobile money equals the total; reference stored; change correct |
| Discount approval | Discount above limit blocked until manager PIN is entered; approval logged |
| Void | Stock returns, payments reverse, original sale marked Voided and still visible |
| Negative stock | Sale blocked when stock is insufficient and override is off |
| Goods receiving | Stock rises by received quantity; carton-to-piece conversion correct |
| Register close | Expected, counted and variance correct; session becomes read-only |
| Price change | Earlier receipts and reports unchanged |
| Tax change | New rate applies from its effective date only; old sales keep their snapshot |
| Jurisdiction | Zanzibar store applies Zanzibar rates; switching a test store to Mainland applies Mainland rates |
| Duplicate submit | Double-clicking Pay creates one sale |
| Receipt | Prints on the store's 80mm printer with "Not a fiscal receipt" visible |
| Reports | Daily summary equals the sum of the sales detail for the same day |
| Backup | A backup restores to a test environment and the day's sales reconcile |

## Roadmap: postponed to Release 2 and later

Work starts on the items below once Release 1 is live in the store. ZRA and TRA fiscal integration comes first in Release 2, because it is the condition for issuing official receipts from the POS itself.

&#91;embedded content: Release roadmap · 3 phases, 2 gates\]

Release 2 starts after the pilot sign-off; fiscal receipts from the POS go live only after ZRA and TRA acceptance.

### Release 2: compliance and operations

| Item | What it adds |
| --- | --- |
| ZRA VFMS integration | Submit sales to ZRA, store fiscal receipt number, verification code and QR; retry and reconciliation |
| TRA VFD integration | Through an approved VFD supplier; fiscal receipts, daily Z-report, reconciliation |
| Fiscal receipts | Official receipt layout per authority; fiscal credit notes; blocking non-fiscal receipts once live |
| Fiscal status report | Submissions by status, rejections and items needing reconciliation |
| Returns and refunds | Full and partial returns against the original sale; restock, damaged or quarantine |
| Credit customers | Customer records, credit limits, balances, statements and receipts of payment |
| Suppliers and purchasing | Supplier records, purchase orders, partial receiving, supplier balances and payments |
| Expenses | Expense categories, records and reports |
| Cash movements | Cash-in and cash-out during a session; audited register reopening |
| Stock counts | Count sessions with approved variances |
| Costing and profit | Weighted-average cost, stock valuation, gross profit report |
| Reports and exports | Purchase, supplier, customer, expense and profit reports; PDF, CSV and XLSX export |
| Localization | Full Swahili interface and messages; 58mm receipt layout |
| Data protection | PDPC registration, data retention policy and breach procedure |
| Operations | Uptime monitoring, error tracking, hardened security, performance targets |
| Reduced VAT rate | Mainland 16% electronic-payment rate, once TRA guidance is issued and if a Mainland branch exists |

### Release 3 and later: scale and growth

| Item | What it adds |
| --- | --- |
| Offline mode | Complete sales during internet outages and sync later, within the fiscal rules |
| Multi-branch | Several shops, stock transfers between branches, consolidated reports |
| Payment gateways | Direct M-Pesa, Mixx by Yas, Airtel Money, HaloPesa and dynamic TANQR with automatic confirmation |
| Advanced inventory | Batch and expiry tracking, scale barcodes for weighed goods, label printing, reorder suggestions |
| Customer growth | Loyalty points, promotions, SMS and WhatsApp receipts |
| Hardware | Cash drawer kick, customer display, broader printer support |
| Analytics | Demand forecasting and advanced dashboards |

## Risks, open questions and appendices

The largest risk is requirements drift, because Release 1 is built on stated assumptions before detailed store input; settings and configuration keep wrong assumptions cheap to change.

### Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Store workflows differ from assumptions | Rework after first demo | Configurable settings (units, price tiers, discount limits, tax categories); review session with the store before go-live |
| Internal receipt mistaken for a fiscal receipt | Tax penalties for the store | "Not a fiscal receipt" on every receipt; interim procedure using the existing fiscal device |
| ZRA VFMS 2026 amendment changes requirements | Release 2 rework | Fiscal adapter isolated from checkout; review the amendment before Release 2 design |
| Internet or power outage at the till | Sales stop | Clear connection banner, cart kept on screen, manual fallback procedure; offline mode in Release 3 |
| Manual mobile-money references not verified | Cash and fraud risk | Labelled "manually recorded"; reconcile against the merchant statement daily |
| Poor product data at import | Wrong prices and stock | Import validation, duplicate barcode checks, preview before import |
| Printer or scanner incompatibility | Slow checkout | Test with the store's actual devices before go-live |

### Open questions

| ID | Question | Affects |
| --- | --- | --- |
| OQ-01 | Which fiscal device or system does the store use today, and from which approved supplier? | Interim procedure, Release 2 route |
| OQ-02 | Which TRA obligations apply to the store besides ZRA VAT? | Tax settings, reports |
| OQ-03 | Will Release 2 integrate directly with ZRA VFMS and a TRA VFD supplier, or through one approved provider for both? | Release 2 architecture and cost |
| OQ-04 | How many tills and cashiers per shift? | Register design, licences |
| OQ-05 | Does the store sell by weight, break cartons, or use wholesale prices? | Should-priority items |
| OQ-06 | What discount limits, variance threshold and negative-stock policy apply? | Settings defaults |
| OQ-07 | Where will the system be hosted, and who runs backups? | Operations, data protection |
| OQ-08 | Which scanner and printer models are in the store? | Hardware testing |

### Appendix A: navigation

| Menu | Screens |
| --- | --- |
| Dashboard | Today's sales, payment mix, top products, low stock |
| Point of Sale | New sale, held sales, sales history, voids |
| Products | Product list, add/edit, categories, units, import |
| Inventory | Stock on hand, movements, receiving, adjustments, low stock |
| Cash Register | Open, X-report, close, session history |
| Reports | Sales, payments, stock, register |
| Settings | Store, tax and jurisdiction, payment methods, receipt, users and roles |

### Appendix B: technology baseline

| Layer | Choice |
| --- | --- |
| Frontend | React with TypeScript and Tailwind CSS |
| Backend | Django and Django REST Framework, modular apps |
| Database | PostgreSQL with numeric money fields, foreign keys and constraints |
| Background jobs | Celery and Redis (reports now; fiscal submissions in Release 2) |
| Deployment | Docker on Linux, HTTPS reverse proxy, automated backups |
| Testing | Unit and API tests for sales, stock and register; end-to-end checkout tests |
