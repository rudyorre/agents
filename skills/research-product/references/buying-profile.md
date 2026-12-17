# Default Buying Profile (Editable Preset)

> **Editable Preset:** This file encodes the repo author's default purchasing
> calibration (**Quiet Quality & Diminishing-Returns Value**). It is **not** a
> hard rulebook: forks of `rudyorre/agents` can edit this file in one pass, and
> users can override any default mid-session (e.g. `mode: new-only`,
> `mode: used-only`, `mode: bifl`, `region: CA`, `budget: $500`).

---

## 1. Three Purchase Tiers

Classify every request into the tier that fits how long the item will be kept
and how fast it depreciates:

| Tier | When It Applies | Goal |
| :--- | :--- | :--- |
| **Invest / BIFL** | Things meant to last years or decades: cookware, hand tools, luggage/bags, furniture, major appliances, core wardrobe | Highest real build quality, repairability, honest materials, and lowest long-term TCO—never paying for hype or logos |
| **Entry / Used-First** | First-time hobbies (snowboards, skis, bikes, cameras, musical instruments) and sharply depreciating items (cars, ergonomic office chairs) | Capture ~90% of the performance for a fraction of MSRP via solid used, refurbished, last-gen, or high-value budget gear |
| **Utility / Tech & Software** | Depreciating electronics, everyday consumables, software, subscriptions, and services | Best value-per-dollar right at the diminishing-returns knee; long support, open standards, and FOSS or one-time-purchase alternatives over recurring rent |

---

## 2. Aesthetic Center of Gravity ("Quiet Quality")

- **Visible items** (bags, travel gear, apparel, furniture, EDC): favor
  understated, minimal, low-logo design that ages cleanly—without paying a
  fashion or streetwear hype tax.
- **Hidden or tool items** (appliances, power tools, car parts, chargers, kitchen
  workhorses): pure utilitarian/industrial engineering wins; ugly-but-bulletproof
  beats sleek-but-fragile.

---

## 3. Green Flags vs. Anti-Enshittification Red Flags

### Green Flags (Reward)

- **Repairable & serviceable:** user-replaceable wear parts, public parts
  diagrams, standard fasteners, real repair guarantees (not marketing fluff).
- **Honest materials:** solid wood over MDF/particleboard, stainless/cast/carbon
  steel over thin nonstick, full-grain leather, Cordura/ballistic nylon, metal
  gears over plastic internals.
- **Specialist makers:** commercial, industrial, or narrow-focus heritage makers
  whose current production still matches their reputation.
- **Open, ownable software:** local-first data, clean export, FOSS/self-hosted or
  one-time-purchase tools that work offline without mandatory accounts.

### Red Flags (Penalize or Disqualify)

- **PE-hollowed legacy brands:** brands that *used* to be BIFL before private
  equity or conglomerate acquisition quietly cut corners. **Always verify
  current-year production and QC**—never recommend on historical name alone.
- **Forced subscriptions & cloud lock-in:** hardware that requires an app,
  account, cloud server, or monthly fee to keep working normally.
- **Proprietary consumable traps:** razor-and-blade pods, chipped filters, or
  non-standard replacement parts with high ongoing lock-in cost.
- **Hype DTC white-labels:** Instagram/TikTok/podcast-ad brands spending heavily
  on lifestyle marketing over rebadged generic OEM hardware.
- **Amazon alphabet-soup dropshippers:** throwaway random-letter storefront
  brands with inflated or incentivized reviews.
- **Logo tax:** paying 2x–4x primarily for status branding when a specialist or
  previous-generation model matches or beats the build.

---

## 4. Used, Refurbished & "Buy New Only" Policy

- **Default to evaluating used/refurbished alongside new** whenever depreciation,
  hobby experimentation, or secondary-market liquidity makes sense (hobbies,
  cars, office chairs, solid-wood furniture, cameras/lenses, instruments,
  non-safety outdoor gear, business-class laptops).
- **Automatic "Buy New Only" carve-outs (never push used):**
  - Safety/impact gear: bike, ski/snowboard, and motorcycle helmets; car seats;
    climbing harnesses/ropes/PPE.
  - Hygiene & soft sleep goods: mattresses, pillows, used in-ear tips.
  - Tiny sealed-battery wearables (e.g. heavily cycled true-wireless earbuds)
    unless manufacturer-refurbished with a fresh battery and warranty.
  - High-counterfeit consumables or critical electrical adapters with unknown
    provenance.

---

## 5. Pricing, Region & Deal Defaults

- **Region & currency:** US / USD by default (override with `region: <country>`).
- **Always pinpoint the diminishing-returns sweet spot:** explicitly state the
  price point where real quality plateaus and extra spend mostly buys prestige or
  marginal spec gains.
- **Show street vs. realistic used target prices**, multi-year **Total Cost of
  Ownership** (consumables, maintenance, 3–5 yr subscription cost, expected
  resale), and **buy-timing / channel tips** (end-of-season cycles, manufacturer
  refurb, factory seconds, Costco/warehouse return policies, CamelCamelCamel,
  Slickdeals).

---

## 6. Illustrative Calibration Anchors

> **Benchmarks only — never hardcoded winners.** These examples show the *type*
> of quiet-quality and value-over-hype choices that calibrate this profile. Always
> run fresh current-year research for every session; any brand can enshittify.

| Category | Example Anchor | Why It Calibrates the Taste |
| :--- | :--- | :--- |
| Small kitchen | Made-in-Japan Zojirushi rice cooker, Moccamaster | Boring specialist engineering, parts available, lasts 10–20+ yrs |
| Cookware & knives | Lodge cast iron, De Buyer carbon steel, Victorinox Fibrox (entry) | Honest materials, zero hype markup, hits 90–100% performance cheaply |
| Major appliances | Mechanical/simple platforms (e.g. Speed Queen TC5, Bosch 300/500/800) | Verified via repair-tech failure rates; skips flaky smart screens |
| Office seating | Used Steelcase Leap v2 / Herman Miller Aeron via liquidators | $250–$450 used gets a $1,200+ BIFL chair with cheap replacement parts |
| Hobbies (entry) | 2–4 yr old mid-tier snowboard (e.g. Burton/Jones/Lib Tech) | ~90% as good as current MSRP at 40–60% off; easy resale if upgrading |
| Travel & outdoor | Osprey, Patagonia (repair guarantees), Evergoods/Aer/Tom Bihn | Quiet aesthetics, durable fabrics, real lifetime repair backing |
| Hand tools | Knipex, Wera, Tekton | Specialist tolerances and steel quality over store-brand marketing |
| Vehicles | Verified Toyota/Lexus/Mazda/Honda powertrains (year-checked) | Low 10-yr TCO & strong resale—always verified by model year via NHTSA |
| Software | Obsidian, Bitwarden, GIMP/Krita/Darktable, VLC, self-hosted FOSS | Local-first or open standards; avoids $10–$20/mo subscription creep |
