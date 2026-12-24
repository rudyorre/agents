# Upstream Provenance (Human Reference)

This file is for humans maintaining `rudyorre/agents`. It is intentionally not
linked from `SKILL.md` so agent harnesses do not load it into context.

This skill is an **adapted, harness-agnostic umbrella skill** rather than a
verbatim `vendor.py` snapshot. Importing the upstream packs verbatim would have
exceeded this repo's always-on token budget (~1,629 tokens for 13 separate
skills) and introduced Claude-only tool/path assumptions.

## Sources

### 1. `maverickmaltin/marketplace-skill`

- **Repository:** https://github.com/maverickmaltin/marketplace-skill
- **Audited commit:** `a465016447334b1c57bfe35b04026bdddf182b49` (2026-12-20)
- **License:** MIT (Copyright (c) 2026 Maverick Maltin — preserved in `LICENSE`)
- **What we kept:**
  - All 4 pure-stdlib Python helper scripts (`market.py`, `comps.py`, `when.py`, `studio.py`), audited for zero network calls and no dynamic execution.
  - Core seller workflows consolidated into `references/selling.md`, `references/pricing.md`, and `references/negotiator.md` (covering all 13 upstream skills: `mp-list`, `mp-price`, `mp-photos`, `mp-available`, `mp-scan`, `mp-pickup`, `mp-timing`, `mp-relist`, `mp-crosspost`, `mp-bundle`, `mp-flip`, `mp-sales`, and `negotiator`).
- **What we changed:**
  - Collapsed 13 top-level skills into 1 umbrella `SKILL.md` (~88 always-on tokens) + on-demand `references/`.
  - Removed Claude-only prose (`Claude in Chrome`, `${CLAUDE_SKILL_DIR}`, Higgsfield-only photo studio) so any browser/image tool or manual copy-paste works.
  - Changed the scripts' default state directory from `~/.claude/marketplace` to `~/.local/share/marketplace` (still honoring `$MARKETPLACE_HOME`).
  - Removed unattended "autopilot" sending—all outbound messages and live listing edits require explicit per-batch/per-action user approval.

### 2. `velinussage/marketplace-scout`

- **Repository:** https://github.com/velinussage/marketplace-scout
- **Audited commit:** `93d545bfacb9a23fdf6834eee08da674138963bf` (2026-05-20)
- **License:** MIT (Copyright (c) 2026 velinussage — preserved in `LICENSE`)
- **What we adapted:**
  - Buyer-side criteria scouting, comp/retail deal-scoring ladder, and inbound/outbound scam safety catalog distilled into `references/buying.md`.
  - No upstream scripts were copied from this repo; its Hermes-specific `browser-harness` and Chrome-history scraping steps were omitted.
