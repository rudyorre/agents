# Selling on Facebook Marketplace

All commands use `<scripts>` = the `scripts/` folder next to `SKILL.md` and
store state in `~/.local/share/marketplace/` (or `$MARKETPLACE_HOME`).

## 1. Write a listing from photos

1. **Inspect every photo** (attached or in a folder; on macOS, `studio.py prep`
   converts `.HEIC` to JPEG). Note readable brand/model labels, color,
   included accessories, and every visible flaw.
2. **Never invent facts.** Don't guess a model number, size, "barely used",
   "works perfectly", or "smoke-free" unless shown or stated by the user.
3. **Check seller rules** (`python3 -I <scripts>/market.py status`). If pickup
   spot, free times, or payment are missing, ask once in one message and save
   with `market.py rule`.
4. **Ask ≤ 4 missing questions** in one short list (only what applies): does it
   work / tested?, exact model label, what's included, dimensions (furniture),
   unphotographed defects.
5. **Price it** via [pricing.md](pricing.md) unless the user already set a
   price. Never put the private lowest price in the listing.
6. **Produce the listing** (the user reviews and publishes it themselves):
   - **Title (~60 chars):** searchable `Brand Model Item, Key Detail` — no ALL
     CAPS, no emoji, no price in the title.
   - **Price, Category, Condition** (`New`, `Used - Like New`, `Used - Good`,
     `Used - Fair`) with a one-line reason.
   - **Description:** one-line hook, honest condition & flaws, what's included,
     dimensions if relevant, general pickup area + availability + payment.
     Never include a home address, phone number, or email.
   - **Photo order:** clearest full-item shot first, then details/labels/flaws.
7. Save the listing to `~/.local/share/marketplace/listings/<slug>.md` and
   register the item with `market.py item "<name>" --list <price> --lowest <floor>`.
8. **Optional browser-assisted draft** (when a connected browser is available
   and the user asks to draft/post from the harness; otherwise hand over the
   copy-paste listing):
   - Open `https://www.facebook.com/marketplace/create/item` (hand back to the
     user if Facebook asks to log in or verify).
   - Batch-upload untouched camera originals via
     `input[type="file"][accept*="image"]`.
   - Fill Title, Price, and Description (for long descriptions >500 chars, use
     paste or a higher input timeout and verify the full text wasn't truncated).
     Category and Condition are custom React comboboxes, not native `<select>`
     elements—click to open and pick the matching option.
   - Confirm any **Add AI label** toggle is **OFF**.
   - Click **Save draft** (stop before **Publish** unless the user explicitly
     approves publishing live) and share clickable links to the draft edit URL
     and `https://www.facebook.com/marketplace/you/selling/`. Once live, verify
     no `"AI content"` badge appeared and run
     `market.py item "<name>" --status listed`.

## 2. Scan a room / garage / closet

From room photos, list sellable items, estimate ballpark values with
`python3 -I <scripts>/market.py worth`, and sort into four buckets:
**Sell individually**, **Bundle**, **Donate/Give away**, and **Prohibited on
Marketplace** (weapons, medical devices, recalls, alcohol, etc.). Highlight
the top 3 items to list first.

## 3. Studio photos (optional — AI-badge warning)

**Default to untouched camera originals** (inspect backgrounds for people,
mail, or PII before uploading). Meta's provenance/AI scanners frequently stamp
listings using AI-edited studio photos with an `"AI content"` badge that hurts
buyer trust and often requires deleting and relisting to clear. Warn the user
about this risk before generating AI studio edits.

```bash
python3 -I <scripts>/studio.py prep <photos...> --item "<item>"
python3 -I <scripts>/studio.py prompt --look white   # white | gray | wood | floor
python3 -I <scripts>/studio.py check --item "<item>" --flaws "<flaw 1>" ...
python3 -I <scripts>/studio.py page --item "<item>" orig.jpg=studio-1.jpg
```

If the user still wants AI studio edits, use `studio.py prompt` (which
explicitly preserves every scratch/wear mark) and run the honesty checklist
(`studio.py check`) against the original photo—if an edit hides a flaw or
alters the item, discard it and keep the original.

## 4. Posting time, relisting, bundles, crossposting & sales

- **Best time to post:**
  `python3 -I <scripts>/when.py --item "<item>" --kind small|big --price <n> [--free "..."] [--ics out.ics]`
- **Relist / price drops:** `python3 -I <scripts>/market.py relist` lists stale
  items and scheduled drops (never below the private floor). Show the proposed
  changes to the user before touching any live listing.
- **Bundles:** `python3 -I <scripts>/market.py bundle ...` to price multi-item
  lots.
- **Crossposting (eBay / OfferUp / Craigslist):** adapt shipping/fee notes and
  remind the user to remove listings everywhere else once sold.
- **Sales log:** `python3 -I <scripts>/market.py sold --item "<item>" --price <n> [--buyer "<name>"]`
  and `python3 -I <scripts>/market.py sales` for totals and stats.
