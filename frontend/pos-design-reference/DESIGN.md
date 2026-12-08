---
name: Duka
description: A clear, cashier-first retail counter.
colors:
  primary: "#0875db"
  navigation: "#103d5d"
  canvas: "#f5f7fa"
  surface: "#ffffff"
  ink: "#1c2b3a"
  muted: "#647281"
  border: "#e5eaf0"
  selection: "#eaf4ff"
  success: "#217653"
  warning: "#955216"
typography:
  headline:
    fontFamily: "Manrope, Segoe UI, sans-serif"
    fontSize: "25px"
    fontWeight: 800
    lineHeight: 1.3
    letterSpacing: "-0.9px"
  body:
    fontFamily: "Manrope, Segoe UI, sans-serif"
    fontSize: "13px"
    lineHeight: 1.5
  label:
    fontFamily: "Manrope, Segoe UI, sans-serif"
    fontSize: "12px"
    fontWeight: 700
rounded:
  small: "6px"
  control: "8px"
  product: "12px"
spacing:
  tight: "8px"
  regular: "12px"
  section: "24px"
  catalog: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "9px"
    height: "53px"
    padding: "0 17px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 14px"
---

# Design System: Duka

## Overview

**Creative North Star: "The Clear Retail Counter"**

An operational interface adapted from the user's supermarket POS reference.
White working surfaces, photographic inventory and familiar controls keep
attention on the current transaction. Brand and store names are placeholders.

**Key Characteristics:**
- Ocean-blue navigation and a single bright action color.
- Compact, readable product and receipt data.
- Real product imagery rather than decorative illustrations.

## Colors

Primary blue identifies selections and the payment action. Ocean blue groups
navigation. The neutral canvas separates the catalog from the white receipt.
Green and amber communicate change due and low stock.

**The Action Color Rule.** Saturated blue identifies the current location,
selection or primary action, not every inactive control.

## Typography

Manrope is bundled locally with its OFL license. Names and payment choices use
12px or larger, general interface copy uses 13px, and major headings use
18-27px. Secondary metadata remains 11px in this dense prototype; validate this
density on the store's actual screen before treating it as a production default.
Amounts use tabular numerals.

## Layout

Desktop uses a narrow navigation rail, a flexible catalog, and a 388px receipt.
The catalog has four columns, then three below 1250px and two below 1000px.
At 760px the receipt follows the catalog. Below 540px navigation becomes a
compact top strip and the product grid stays two columns.

All pages load `styles.css` for the existing shell, tokens and product sprite.
Stock management adds `stock.css`: inventory and a 326px ledger sit side by side.
Below 1180px the ledger follows the inventory; below 760px table rows become
labeled product blocks while retaining cost, value and reorder information.

Reports adds `reports.css`: a shared summary strip precedes a two-column chart
and analysis grid. Panels stack below 1050px. Product rows become labeled blocks
below 760px. Chart axes and day labels remain HTML text at a readable size while
the SVG data plot adapts to its container. Owner mobile navigation keeps Stock
and Reports available together; cashier reports remain locked.

Sales history adds `sales.css`: a bounded transaction list sits beside a
354px receipt panel. The receipt follows the list below 1100px. Transaction
rows use labeled blocks below 760px; receipt action buttons stack below 360px.
Four native radio choices expose read-only receipt examples, independently of
the transaction status filter. Owner mobile navigation now keeps Sell, Sales,
Stock and Reports visible; cashier navigation keeps Sell, Sales and Stock.

Category controls scroll horizontally instead of shrinking their labels.
The mobile footer links directly to the receipt. No fixed overlays cover
products or payment controls.

## Elevation & Depth

Surfaces are flat, separated by fine borders and tonal background changes.
There are no decorative shadows or entry animations. Hover and focus states
identify controls without shifting the layout.

## Shapes

Product cards use gently rounded 12px corners. Inputs and secondary controls
use 8-10px corners. Circular shapes are reserved for avatars and quantity badges.

## Components

- Product cards contain a photographic sprite, selling unit, selling price and
  stock state. The out-of-stock example is disabled.
- Category chips use native radio inputs and CSS `:has()` filtering.
- Payment tiles use native radio inputs; selecting mobile money or split shows
  the relevant explanatory panel.
- The cash amount is deliberately read-only: this static design does not
  calculate transactions.
- Icons are authored, consistently stroked SVG symbols.
- Focus indicators and native keyboard radio navigation are preserved.
- The stock summary and table use the same flat borders and typography. Stock
  filters use native radios, and native popovers show read-only receiving and
  adjustment examples. Save actions stay disabled in the design.
- Report charts and product tables switch with native radios. Current-period
  sales use the primary blue; previous-period lines are dashed. Payment-chart
  colors have a matching text table. Date presets are draft-only, and downloads
  contain explicitly labeled sample CSVs.
- Sales-history status filters use the existing category-chip language.
  Receipt items and totals are read-only; refund and void records retain their
  reasons and approving owner. Mutating actions and printing remain disabled.

## Do's and Don'ts

- Do keep selling price, unit and stock information together.
- Do keep sample data visibly identified as sample data.
- Do keep costs, profit and owner-only edits out of the cashier view.
- Don't imply that a disabled UI control supplies backend authorization.
- Don't add payment processing, inventory writes or fiscal claims to this mockup.
