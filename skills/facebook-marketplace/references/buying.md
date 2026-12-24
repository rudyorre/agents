# Buying, Criteria Scouting, Deal Scoring & Scam Guard

Use this workflow when searching Facebook Marketplace to buy something,
vetting specific listings against criteria, or drafting buyer outreach.
**Never message a seller without explicit per-message user approval.**

## 1. Lock the buying brief

Before scouting or scoring, confirm (don't assume or reuse stale criteria):
- **Target item:** product family, preferred brands/models (and clones to reject)
- **Budget:** target buy price and hard max budget
- **Condition:** acceptable wear/flaws and must-have accessories
- **Logistics:** pickup radius / city and whether shipping is acceptable

## 2. Scout & capture listings

Search Marketplace via a connected browser tool (or work from URLs/screenshots
the user pastes). For each candidate listing (`/marketplace/item/...`), record:
- Title, asking price, location/distance, listing age, and URL
- Visible condition, flaws, included accessories, and model/label verification
- Seller signals (account age, ratings, duplicate listings, vague stock photos)

Drop $0/placeholder-price spam, wrong models, and listings outside hard
dealbreakers.

## 3. Score each serious candidate (distribution, not vibes)

Benchmark every shortlisted listing against:
1. **Sold comps:** recent completed sales (eBay/Mercari/specialized forums) via
   `python3 -I <scripts>/comps.py --item "<item>" --sold ... --asking ...`
2. **Local used comps:** nearby Marketplace asking prices (expand radius if sparse)
3. **Retail anchor:** current new/refurbished street price (not inflated MSRP)
4. **Condition & convenience adjustments:** defects, missing parts, cleaning/repair
   cost, and drive distance.

Assign a verdict and a 3-point **offer ladder**:
- **Verdict:** `Exceptional` | `Strong` | `Fair` | `Weak` | `Overpriced` | `Suspicious`
- **Offer ladder:** `Open` (polite initial offer) / `Likely` (fair target) / `Walk-away` (hard cap)

Present a ranked shortlist table with verdict, asking price vs. comp median,
offer ladder, pros/risks, and direct listing links.

## 4. Scam & safety guard (inbound and outbound)

Check every seller message and every buyer draft against these rules:

- **Block / walk away on any single hit:**
  - Off-platform upfront payment asks before inspecting in person (`Venmo`,
    `Zelle`, `Cash App`, `Apple Pay`, `wire`, `crypto`/`BTC`, `gift card`,
    `check`, `money order`)
  - Upfront deposit / holdback requests before seeing the item
  - Requests for a phone verification / Google Voice / 6-digit code
  - External links to "confirm payment" or "verify identity"
  - Refusal to meet in a public, well-lit spot or inspect/test the item first
- **Warn (2+ hits -> suspicious):**
  - Asking to ship on a local-pickup listing
  - Premature requests for phone number, email, or home address
  - Steeply underpriced high-demand item from a brand-new or empty profile
  - Stock photos only, or evasive answers about testing/serial numbers

## 5. Buyer outreach & pickup

Draft short, polite messages (ask 1–2 concrete verification questions before
haggling, e.g. model label / works as expected, then propose the `Open` offer
and pickup window). Present the exact message to the user for approval before
sending. Meet in daylight at a public spot, test the item, and pay only in
person once satisfied.
