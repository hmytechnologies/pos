# Store POS

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Static HTML and CSS, explicitly requested. No framework, JavaScript, backend,
deployment, or production payment integration in this deliverable.

## Users

Store owners and cashiers in Tanzanian retail shops.

## Product Purpose

Fast checkout backed by accountable stock movements and cashier controls.

## Capabilities and Constraints

- Cashiers sell and look up products, without accessing cost, profit, price edits,
  or sale deletion.
- Base-unit selling; purchase packs and weighted average costing belong to
  stock-in.
- Cash, M-Pesa, Tigo, Airtel, and split payments are planned.
- One store per tenant; online-first. Fiscal integration and offline queues are
  explicitly later work.
- The static designs cover cashier checkout and sales history, owner stock
  management and owner reports, not the complete phased system.
- Stock management shows on-hand units, reorder levels, weighted average cost,
  stock value and a movements ledger. Receiving and adjustment panels are
  illustrative, read-only examples; they do not change inventory.
- Reports use a fixed illustrative seven-day period with comparisons, gross
  profit, product performance, payment allocation and stock-health information.
  Chart and table views switch with CSS; date controls cannot apply a new
  period. CSV downloads contain the same fixed sample figures.
- Sales history shows a complete illustrative day of transactions, status
  filters and four read-only receipt examples. Refund/void records preserve
  reasons and owner approvals. Cashiers see no costs or profit. Search, refunds,
  voiding, date changes and receipt printing are not implemented as live actions.

## Evidence on Hand

The supplied pos.jpg is the visual reference. No store identity or live inventory
was supplied. Store identity, prices, quantities, and customer information in
the design are illustrative, not operating data.

## Open Decisions

The user approved the checkout's visual style and requested the same style for
stock management and reports. The placeholder name "Duka" and the example store may be
replaced without changing the layout.
