# Sources, Category Playbooks & Checklists

Load this reference during Stage 3 to target the highest-signal communities,
secondhand markets, and inspection checks for the category at hand.

---

## 1. Source Trust Hierarchy

1. **Primary (Weight Highest):**
   - **Niche enthusiast subreddits & specialist forums:** `r/BuyItForLife` plus
     category subs (`r/snowboarding`, `r/onebag`, `r/Appliances`, `r/espresso`,
     `r/whatcarshouldibuy`, `r/Headphones`, `r/selfhosted`, `r/Tools`, etc.).
     Favor 1–5 year ownership updates and teardown posts over unboxing hype.
   - **Independent labs & repair technicians:** RTINGS, Project Farm,
     OutdoorGearLab, iFixit, Yale Appliance service-rate data, independent
     mechanic channels (e.g. The Car Care Nut, SavageGeese), cobblers/tailors,
     and audio measurement forums (Audio Science Review).
   - **Software & tech consensus:** Hacker News (`research.py search --sources hn`),
     GitHub activity/issues (`--sources github`), privacy/local-first communities.
2. **Secondary (Cross-Check Only):**
   - Wirecutter, Consumer Reports, Car and Driver. Good for spotting mainstream
     baselines and glaring flaws, but verify against community/technician data
     for affiliate drift or lagging updates.
3. **Ignore / Hard-Filter:**
   - SEO "Top 10 Best X in 2026" affiliate farms, Amazon star averages without
     critical-review filtering, sponsored YouTube/TikTok/podcast endorsements,
     and unverified DTC brand claims.

---

## 2. High-Signal Search Query Patterns

Combine native web search with targeted negative/longevity queries:

- **Long-term ownership:** `site:reddit.com/r/<sub > "<model>" ("after 2 years" OR "long term" OR "still holding up")`
- **Failure modes & regret:** `"<model>" ("problems" OR "failed" OR "broke" OR "regret") <current-year-or-prior>`
- **Enshittification check:** `"<brand>" ("quality declined" OR "private equity" OR "acquired" OR "not what it used to be")`
- **Lab & tech data:** `site:rtings.com "<category>"` or `site:outdoorgearlab.com "<category>"`
- **Used street comps:** `"<model>" used price OR "sold" site:reddit.com` + `research.py links "<model>" --category <cat>`

---

## 3. Category Playbooks

| Category | Primary Sources | Secondhand & Deal Channels | Used-Inspection Checklist |
| :--- | :--- | :--- | :--- |
| **Hobbies & Outdoor** (snowboards, skis, bikes, camping, instruments, cameras) | `r/snowboarding`, `r/skiing`, `r/whichbike`, `r/CampingGear`, `r/photography`, OutdoorGearLab, MPB/KEH guides | FB Marketplace, eBay Sold comps, REI Re/Supply, Geartrade, SidelineSwap, Reverb (music), MPB/KEH (cameras), end-of-season sales (Mar–May for winter gear) | **Boards/skis:** core shots, edge cracks/delamination, binding strap rot (skip >7–8 yr old plastic bindings). **Bikes:** frame cracks, drivetrain wear, wheel true. **Cameras:** shutter count, sensor dust/fungus. |
| **Travel & EDC** (bags, luggage, jackets, footwear) | `r/onebag`, `r/ManyBaggers`, `r/goodyearwelt`, `r/BuyItForLife`, Pack Hacker, Rose Anvil (leather teardowns) | REI Re/Supply, Patagonia Worn Wear, eBay Sold, Poshmark/Grailed (watch fakes), brand seconds/outlet | Zippers (YKK/AquaGuard peeling), DWR/PU coating flaking or sticky interior, seam tape, sole wear & recraftability (Goodyear welt vs cemented). |
| **Tech & Electronics** (laptops, monitors, audio, smart home) | RTINGS, iFixit (`research.py search --sources ifixit`), Notebookcheck, `r/ThinkPad`, `r/Monitors`, `r/HomeAssistant`, HN | Manufacturer refurb (Apple/Dell/Lenovo Outlet), Swappa, Back Market, eBay Sold, Costco (90-day return + extended warranty) | Battery cycle count & health %, screen burn-in/dead pixels, port wobble, iCloud/MDM/BIOS lock check, remaining OS/security update window. |
| **Software & Subscriptions** | HN (`--sources hn`), GitHub (`--sources github`), `r/selfhosted`, `r/privacy`, AlternativeTo | FOSS / self-hosted, one-time licenses, family/annual bundles, educational/bundle deals | Verify active maintenance (`pushed_at`, open critical bugs), data export format (Markdown/CSV/SQLite), offline usability, pricing history (bait-and-switch). |
| **Cars** (used & new) | `research.py car <year> <make> <model>` (NHTSA recalls & complaints), `r/whatcarshouldibuy`, model-specific forums, mechanic channels (Car Care Nut, etc.) | AutoTempest, CarGurus, private-party FB/Craigslist (with PPI), CPO only when warranty math beats private-party + cash reserve | Run VIN recall check, Carfax/AutoCheck history, **independent Pre-Purchase Inspection (PPI)**, rust/undercarriage check, maintenance records, tire/brake life, model-year/engine/transmission-specific defects. |
| **Major Appliances** | `r/Appliances`, Yale Appliance reliability reports, Ben's Appliances and Junk, independent repair techs | Costco (delivery + haul-away + 2-yr warranty), local scratch-and-dent outlets, holiday sales (Memorial Day, Labor Day, Black Friday) | Avoid unnecessary ice-in-door fridges & Wi-Fi boards; verify parts availability & local service network; for used units test full cycle, check seals/bearings/rust, and factor haul-away/install costs. |
| **Furniture & Home** | `r/BuyItForLife`, `r/OfficeChairs`, woodworking/upholstery forums | Office liquidators (for Steelcase/Herman Miller), FB Marketplace, Craigslist, estate sales, AptDeco | Solid hardwood + mortise/tenon or dovetail joinery vs MDF/veneer; check wobble, drawer glides, gas-cylinder & mesh tension on chairs; inspect upholstery for odors/pests (avoid soft-fabric mystery stains). |

---

## 4. Big-Ticket Expansion Checklist (Cars, Appliances, Furniture, >$500)

Automatically expand the final answer for major purchases to cover:

1. **5–10 Year TCO & Break-Even:** run `research.py tco` including maintenance,
   consumables/fuel/insurance delta, delivery/installation, and expected resale.
2. **Model-Year & Trim Traps:** specify *which* exact years, engines, or revisions
   to target vs. avoid (never recommend a nameplate blindly).
3. **Serviceability & Warranty Reality:** parts availability, typical repair
   costs out of warranty, and whether extended warranties/Costco perks actually
   pay off.
4. **Inspection & Negotiation Steps:** concrete PPI / in-person test checklist and
   realistic fair-price negotiation range.
