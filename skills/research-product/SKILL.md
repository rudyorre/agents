---
name: research-product
description: >-
  Research products, gear, software, and big-ticket purchases (cars, appliances,
  furniture) using an anti-hype, quality-and-value framework. Use when the user
  asks what to buy, wants product or brand recommendations, asks "is X worth it"
  or "A vs B" before buying, weighs used vs. new for a hobby or purchase, or
  wants to vet a specific listing or subscription.
---

# Research a Product

Research physical goods, travel gear, software, and big-ticket purchases (cars,
appliances, furniture) to find the highest real quality per dollar—cutting
through hype, logo tax, and enshittification.

## References & Helper

- [Buying philosophy, tiers, red flags & taste anchors](references/buying-profile.md)
- [Category sources, marketplaces, inspection & big-ticket checklists](references/sources-and-playbooks.md)
- [Token-saving API fetcher, TCO/break-even math & link builder](scripts/research.py)

## Locating `scripts/research.py`

1. **Preferred:** Set `SKILL_DIR` to the parent directory of the `SKILL.md` path
   shown when your harness loaded this skill, and run
   `python3 "$SKILL_DIR/scripts/research.py" ...`.
2. **Cross-harness fallback** (POSIX / macOS bash 3.2 safe; runs from any CWD):

```bash
find_research_py() {
  d="$PWD"
  while [ "$d" != "/" ]; do
    for p in "$d/.agents/skills/research-product/scripts/research.py" "$d/.claude/skills/research-product/scripts/research.py"; do
      [ -f "$p" ] && { printf '%s\n' "$p"; return 0; }
    done
    d="$(dirname "$d")"
  done
  cs_dir="$(printenv CLAUDE_SKILL_DIR 2>/dev/null || true)"
  for p in \
    "${cs_dir:+$cs_dir/scripts/research.py}" \
    "$HOME/.gemini/config/skills/research-product/scripts/research.py" \
    "$HOME/.claude/skills/research-product/scripts/research.py" \
    "${CODEX_HOME:-$HOME/.codex}/skills/research-product/scripts/research.py" \
    "$HOME/.agents/skills/research-product/scripts/research.py" \
    "$HOME/agents/skills/research-product/scripts/research.py"; do
    [ -n "$p" ] && [ -f "$p" ] && { printf '%s\n' "$p"; return 0; }
  done
  return 1
}
```

## Workflow

### Stage 1 — Smart Intake & Tier Classification

Read [references/buying-profile.md](references/buying-profile.md) and classify
the purchase into one of three tiers:

- **Invest / BIFL:** long-lasting goods (tools, cookware, bags, furniture,
  appliances) — prioritize durability, repairability, honest materials, and
  quiet quality.
- **Entry / Used-First:** first-time hobbies (snowboards, bikes, cameras,
  instruments) and fast-depreciating items — aim for ~90% of top performance
  via solid used, refurbished, last-gen, or high-value budget gear.
- **Utility / Tech & Software:** depreciating tech, commodities, software, and
  subscriptions — hit the diminishing-returns sweet spot and check FOSS or
  one-time-purchase alternatives before recurring subscriptions.

Decide whether to ask or research immediately:

- **Specific brief, direct vetting (`is X worth it?`), listing check, or
  `A vs B`:** state the inferred tier and assumptions in 1 line, then go
  straight to Stage 2.
- **Sparse brief** (e.g. "I need a snowboard" or "what chef's knife should I
  buy?"): ask at most **2–4 bundled plain-text questions** before searching
  (keep-long-term vs. entry/used, primary use case or sizing, budget ceiling &
  hard constraints) so the flow works identically across harnesses. If the user
  asks for a fast pass without questions, proceed with stated defaults.

### Stage 2 — Automated Helper Pass (Save Tokens First)

Run `scripts/research.py` before broad web browsing whenever its subcommands
apply, so compact structured JSON replaces raw HTML pages:

```bash
RES="$(find_research_py)"   # or "$SKILL_DIR/scripts/research.py"
# Tech/software discussions, FOSS alternatives, and electronics repairability:
python3 "$RES" search "<query>" --sources hn,github,ifixit --limit 5
# Mandatory for cars (exact NHTSA recalls + ranked owner complaint components):
python3 "$RES" car <year> <make> <model>
# Clickable eBay Sold comps, niche Reddit, price-history & secondhand links:
python3 "$RES" links "<query>" --category <general|hobby|outdoor|tech|car|appliance|furniture|software>
```

Pick only the `--sources` relevant to the item (`hn,github` for software;
`hn,ifixit` for electronics/appliances; skip `search` for non-tech goods where
web search + `links` fit better).

### Stage 3 — Targeted Web Research & Anti-Enshittification Filter

Read [references/sources-and-playbooks.md](references/sources-and-playbooks.md)
and use native web search/fetch with these rules:

1. **Source hierarchy:** prioritize niche Reddit subs (`r/BuyItForLife`,
   category subs), specialist forums, independent labs/repair technicians
   (RTINGS, Project Farm, OutdoorGearLab, iFixit, Yale Appliance, mechanic
   channels), and HN/GitHub for software. Use Wirecutter / Consumer Reports only
   as a cross-check. **Ignore** SEO affiliate listicles, Amazon alphabet-soup
   dropshippers, hype DTC white-labels, and sponsored influencer lists.
2. **Verify current-year production:** never recommend a brand on historical
   reputation alone—check recent owner reports for private-equity buyouts or
   quiet cost-cutting.
3. **Evaluate used/refurbished alongside new** whenever depreciation or entry
   value makes sense, **except** safety/hygiene carve-outs (helmets, car seats,
   climbing/safety PPE, mattresses, heavily cycled sealed-battery wearables —
   recommend new only).
4. **Apply quiet-quality aesthetics:** understated, low-logo design for visible
   items without fashion markup; pure utilitarian function for hidden/tool items.
5. **Disclose unknowns honestly:** if live search is unavailable or current
   pricing/QC cannot be verified, state that explicitly instead of guessing.

### Stage 4 — Deterministic TCO & Break-Even Check

Whenever comparing used vs. new, cheap vs. BIFL, subscription vs. one-time/FOSS,
or products with consumables/maintenance, run `research.py tco` instead of
mental math:

```bash
python3 "$RES" tco --years 5 --uses-per-year 20 \
  --option "name=Used Mid-Tier,upfront=220,annual=25,resale=100" \
  --option "name=New Flagship,upfront=650,annual=25,resale=250"
```

Option fields: `name`, `upfront`, `annual`, `monthly`, `resale`, `lifespan`
(use `lifespan` when a cheaper item wears out and must be replaced within the
horizon).

### Stage 5 — Tiered Shortlist & Multi-Turn Refinement

Present a crisp, US/USD-default recommendation:

1. **Verdict & Diminishing-Returns Sweet Spot** (1–2 lines: inferred tier, where
   real quality plateaus, and where extra spend buys mostly hype/marginal gain).
2. **Shortlist Table (3–4 slots)** — adapt slots to the request (**Sweet Spot**,
   **Best Used / Entry**, **BIFL Step-Up**, plus **Overhyped / Skip** naming a
   popular trap and why to skip it):

```markdown
| Slot | Pick | Street / Used Target | Why It Wins | Known Flaws | Longevity / TCO |
```

3. **Where & When to Buy:** best retail/refurb/secondhand channels, seasonal
   cycles or factory-seconds/Costco tips, plus the most useful links from
   `research.py links` (especially eBay Sold comps for used targets).
4. **Used-Buyer Inspection Checklist:** 3–5 concrete checks whenever buying used
   makes sense. For big-ticket purchases (cars, appliances, furniture, >$500),
   automatically expand with the Section 4 checklist in
   [references/sources-and-playbooks.md](references/sources-and-playbooks.md).
5. **Sources & Freshness:** 2–3 lines citing the communities/testers behind the
   consensus, current-year QC check, and any unverified gaps.

Close with a 1-line follow-up prompt (`vet a listing`, `compare #1 vs #2`,
`adjust budget`, `mode: new-only`). When the user pastes a secondhand listing on
a follow-up turn, judge asking price against sold comps, flag red flags in the
listing, and list 2–4 concrete questions to ask the seller.
