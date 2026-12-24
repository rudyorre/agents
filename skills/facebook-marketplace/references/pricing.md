# Pricing Comps & Flip Analysis

Asking prices are noise—base recommendations on **real completed sales** first,
using local Marketplace asking prices only as a ceiling/competition check.

## 1. Gather comps

Collect 4–10 recent completed sales for the exact brand, model, and comparable
condition (via web search, eBay sold listings, Mercari/Reverb/Swappa sold data,
or user-provided comps), plus 3–5 local asking prices if available. If fewer
than 3 real sales are found, say so explicitly and mark confidence as low.

## 2. Run `comps.py`

```bash
python3 -I <scripts>/comps.py \
  --item "<exact brand + model>" \
  --sold 120 135 110 140 125 \
  --asking 150 160 145 \
  --sources "eBay sold, local Marketplace"
```

Or pass a text file (one sale per line, price first) for dated/detailed comps.
Use `--json` when composing structured reports.

Present:
- **Recommended list price** (room for normal haggling)
- **Expected sale range** (based on sold median/spread)
- **Suggested private floor** (never shown in the listing or to buyers)
- **Comp table** (source, condition, price, date/notes) so the user can verify.

## 3. Evaluate a flip

```bash
python3 -I <scripts>/market.py flip \
  --item "<item>" --buy <buy_price> --sold <p1> <p2> <p3> ...
```

Track active/completed flips with `python3 -I <scripts>/market.py flips`.
Account for drive time, cleaning/repairs, missing parts, and local sell-through
before calling a flip worthwhile.
