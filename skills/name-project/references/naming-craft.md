# Naming Craft: Lenses, Anti-Slop, CLI Pairing & Rubric

Use this reference during **Stage 0** (Plain-vs-Creative Gate), **Stage 2** (Divergent Generation & Pre-Filter), **Stage 5** (Refinement), and **Stage 6** (Finalist Scoring).

---

## 1. Plain-vs-Creative Triage (Stage 0)

Not every repository deserves a clever brand name. Recommend a **plain descriptive slug** first whenever the project is:

- **Personal meta-infra or identity:** `dotfiles`, `agents`, `rudyorre`, `rudyorre.com`, `rudbase` (zero clone/recall friction matters more than branding).
- **Throwaway sandboxes:** `scratch`, `scratch2`, `*-test`, one-off experiments.
- **Coursework or study archives:** course codes or literal topic names (`CS-31`, `pos-tagger`, `ngram`, `linear-regression`).
- **Forks, templates & ecosystem conventions:** `action-*` GitHub Actions, `pytest-*`, `eslint-plugin-*`, `homebrew-*`, `ui` component starters.

Use a **creative name** when the project is a standalone tool, CLI, daemon, library, or web app with its own identity that will be typed repeatedly, cited in docs/skills, or deployed to its own URL.

---

## 2. Nine Creative Lenses

Draw across **at least 6 of the 9 lenses** in Round 1 so the batch spans genuinely different structural styles instead of 30 variations on one pun.

| # | Lens | Mechanism & Mental Move | Exemplars | Guardrail |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Idiom & Double-Meaning** | Everyday word or phrase re-lit literally by what the software does | `hearsay`, `sideline`, `git`, `cargo`, `cask`, `vagrant` | Both meanings must click within 2s of reading the 1-liner |
| **2** | **Homage & Phonetic Riff** | Mutate one piece of an ancestor tool or brand (prefix, rhyme, vowel, stem) | `tensorfaux`, `pregravity`, `monkeystyle`, `groovie`, `autofit`, `just` | No lazy `PyX`/`OpenX`/`X2`; the twist must add wit or clarity |
| **3** | **Physical Craft & Tool** | Concrete implement from carpentry, printing, surveying, tailoring, kitchen | `ruff`, `caddy`, `helm`, `packer`, `loupe`, `plumb`, `caliper`, `collet` | Use specific tactile implements; never `Forge`, `Anvil`, `Loom`, `Foundry` |
| **4** | **Tactile Verb-Noun / Alliteration** | Clipped domain root + punchy Anglo-Saxon sensory verb | `protopeek`, `tcpdump`, `netcat`, `watchman`, `lazygit` | Keep <=11 chars; no hyphens; no `-viewer`/`-tracker`/`-helper` |
| **5** | **Compressed Portmanteau** | Fuse two words cleanly at a shared syllable or phoneme overlap | `ripgrep`, `hyperfine`, `ghostty`, `starship`, `podman`, `biome` | Must read naturally aloud; zero startup vowel drops (`Trackr`) |
| **6** | **Evocative Single Verb / Noun** | One unadorned imperative verb or quiet noun capturing the gesture | `just`, `bat`, `delta`, `stow`, `glow`, `gum`, `mise`, `dust` | High GitHub collision rate — lean hard on overtakeability |
| **7** | **Unix Short Word / Initialism** | 2–5 char mnemonic contraction engineered for terminal speed | `fd`, `rg`, `jj`, `fzf`, `sd`, `xh`, `eza`, `zoxide`/`z`, `jq` | Must keep an obvious mnemonic root + pass `$PATH`/POSIX/Brew checks |
| **8** | **Playful Misdirection & Understatement** | Deadpan humor around the pain, irony, or side-effect of the domain | `burnoff`, `tensorfaux`, `ouch`, `gitleaks`, `bandwhich`, `tokei`, `curlie` | Must stay durable after 50+ invocations; avoid fleeting memes |
| **9** | **Pronounceable Acronyms & Backronyms** | Smooth, speakable short word expanding cleanly to real domain words | `grep`, `curl`, `toml`, `sops`, `yarn`, `awk`, `sed`, `json` | **Spoken-First Test:** sounds like a real word; zero consonant soup (`xqz`) or pretentious Latin/Greek |

---

## 3. Diversity Engine (25–35 Raw -> 20–30 Pre-Filtered)

Prevent single-pun tunnel vision by running these four steps before touching `scripts/check.py`:

1. **4-Bucket Semantic Atom Decomposition:** List 4–5 concrete words each for:
   - *Object / Artifact* (e.g. wire, frame, byte, schema, log)
   - *Core Action* (e.g. unwrap, peek, sniff, tally, drain)
   - *Friction / Context* (e.g. blind hex, expiring quota, zero setup)
   - *Lineage Anchors* (e.g. Protobuf, Monkeytype, `grep`, `jq`, Antigravity)
2. **Stratified Quota Matrix:** Generate **25–35 raw candidates** pulling **3–5 per lens across >=6 of the 9 distinct lenses**.
3. **Hard Structural Caps on the Batch:**
   - **Root-stem cap <= 3:** No stem (e.g. `proto`, `peek`, `fit`) may appear more than 3 times across the batch.
   - **Initial-letter cap <= 4:** Avoid clustering half the list on the same starting letter.
   - **Length spread:** Include >=4 ultra-short (`2–5` chars), a majority medium (`6–10` chars), and <=5 longer (`11–13` chars).
4. **Pre-Filter Purge:** Run the Anti-AI-Slop checks below locally first so `scripts/check.py` receives **20–30 strong, non-slop candidates**.

---

## 4. Anti-AI-Slop Defense

### Hard Bans (Purge Before `check.py`)

- **Cosmic / Mystical slop:** `Aether`, `Ether`, `Lumina`, `Lumen`, `Nova`, `Nebula`, `Zenith`, `Apex`, `Astra`, `Solis`, `Helios`, `Horizon`, `Vertex`, `Vortex`, `Prism`, `Spectrum`, `Aura`, `Mirage`, `Chronos`, `Zephyr`.
- **Sci-Fi / Enterprise slop:** `Nexus`, `Matrix`, `Synapse`, `Cortex`, `Vector`, `Quantum`, `Omni`, `Hyper`, `Meta`, `Cyber`, `Atlas`, `Titan`, `Sentinel`, `Oracle`, `Vanguard`, `Beacon`, `Catalyst`, `Paradigm`, `Synergy`.
- **Overcooked SaaS / DevTool nouns:** `Pulse`, `Flow`, `Spark`, `Wave`, `Stream`, `Sync`, `Shift`, `Snap`, `Dash`, `Bolt`, `Flash`, `Glide`, `Drift`, `Surge`, `Boost`, `Scale`, `Bridge`, `Core`, `Base`, `Hub`, `Nest`, `Deck`, `Grid`, `Mesh`, `Stack`, `Vault`, `Box`, `Lab`, `Studio`, `Works`.
- **Fake Artisan / Workshop clichés:** `Forge`, `Craft`, `Foundry`, `Anvil`, `Loom`, `Kiln`, `Smith` (e.g. `PromptForge`, `CodeCraft`, `AgentLoom`).
- **Lazy AI / Assistant clichés:** `Pilot`, `Copilot`, `Mate`, `Buddy`, `Pal`, `Genie`, `Wizard`, `Bot`, `Mind`, `Brain`, `Sense`, `Sage`, `Whisper` (outside Whisper tools).
- **Hyphens in creative project names:** Strip hyphenated compounds (`proto-peek`, `burn-off`) for creative projects. *(Allowed only for plain/descriptive conventions like `action-*`, `pytest-*`, or skill directory names like `name-project`.)*
- **Pretentious Latin / Greek borrowings:** No pseudo-classical inflation (`Veritas`, `Lexicon`, `Logos`, `Aegis`, `Kinetix`, `Noesis`, `Orbis`, `Eidos`).
- **Banned suffixes & prefixes:** `-io` (startup filler), `-ize`, `-ia`, `-ium`, `-verse`, `-sphere`, `-scape`, `-matic`, `-tron`, vowel-dropped `-r` (`Trackr`, `Peekr`), bare functional `-viewer`/`-tracker`/`-decoder`/`-manager`/`-helper`, and bland `Smart*`, `Easy*`, `Quick*`, `Fast*`, `Super*`, `Ultra*`, `Pro*`, `Open*`, `My*`, `*AI`/`*GPT`/`*LLM`.
- **Generic `Auto*` rule:** Ban bland `Auto*` (`AutoNotes`, `AutoTask`). Permit `Auto*` **only** when it carries an explicit lineage homage AND/OR dual meaning (`autofit` <- `autoresearch` + fitness/model fit).

### Soft Penalty (Strongly Discouraged — Rare Exception Only)

- **`-ify` and `-ly`:** Not a blanket hard ban, but dock **-6 pts** under Anti-Slop Purity unless the candidate is genuine wordplay that passes both the Swap Test and Coffee-Shop Test (never `Docify`, `Fitify`, `Runly`).

### Five Enforcement Tests

1. **Blocklist Gate:** Drop every hard-banned stem/pattern before `check.py`.
2. **The Swap Test (`MailX` / `SqlX` / `FitX`):** For any compound `A + B`, substitute `Mail`, `Sql`, and `Fit` for `A`. If all three sound equally plausible as generic SaaS startups, `B` is dead weight — delete the candidate.
3. **The Coffee-Shop Test:** Say *"I built a small tool called `<name>`"* aloud. If it sounds like a Series A CRM pitch or pharma brand (`Veloxis`, `Nexora`), kill it.
4. **<=8-Word Hook Rule:** Every candidate must carry a <=8-word mechanical rationale explaining the hook (`"Govee + groovy ambient vibe"`). Ban abstract buzzwords (`"evokes speed, clarity, and modern flow"`).
5. **Root Cap (`<= 3`):** Max 3 occurrences of any stem per generation batch.

---

## 5. Repo Name + Bonus CLI Pairing

Repo names optimize for **URL/README clarity (`5–12` chars)**; CLI binaries optimize for **muscle memory and shell hygiene**. Check both repo name and any proposed CLI/alias in `scripts/check.py`.

1. **Default — `CLI == Repo`:** Use one unified name whenever it is short, clean, and collision-free (`hearsay`, `autofit`, `just`, `bat`, `fd`, `fzf`, `atuin`, `mise`, `ruff`, `uv`, `delta`). Don't split names needlessly.
2. **Optional Bonus CLI / Alias (only when it genuinely helps — no rigid 2–4 char box):**
   - **Hot-loop or `>=10`-char repo:** Pair a brand repo with a short 2–4 char binary or shell alias (`ripgrep` -> `rg`, `zoxide` -> `z`, `jujutsu` -> `jj`, `neovim` -> `nvim`). Watch 2-letter global collisions (e.g. Debian packaging `fd` as `fdfind`).
   - **GUI / desktop app / daemon owning the root brand:** Suffix the control CLI cleanly (`groovie` + `grooviectl`, `systemd` -> `systemctl`, `tailscale` -> `tailscaled`).
   - **Web / library-only:** Skip CLI forcing; optimize for `<name>.rudbase.com` subdomain clarity (`protopeek`, `monkeystyle`) and clean package/import names (`tensorfaux`).
3. **Shell Hygiene & Ergonomics:**
   - **Clean typing:** Lowercase only, no hyphens in daily CLI commands, no gratuitous digits. Favor QWERTY hand alternation (`h-s`, `m-i-s-e`, `j-u-s-t`) or smooth home-row rolls (`f-d`, `j-j`) without repeated pinky stretches (`q`, `z`, `p`).
   - **Tab-completion isolation:** Avoid sharing the first 3 chars with ubiquitous dev commands (`git*`, `doc*`, `sys*`, `cur*`, `ssh*`, `py*`, `pip*`, `npm*`, `car*`, `brew*`).
   - **Hard-No Zone:** Never ship a primary CLI binary that collides with POSIX utilities, shell builtins (`cd`, `fc`, `r`, `test`, `eval`, `exec`, `jobs`, `read`, `type`, `hash`, `time`, `alias`, `wait`), GNU/BSD/macOS coreutils, or active Homebrew primary names.

---

## 6. 100-Point Evaluation Rubric (Finalist Scoring)

Aligned with priority order: **GitHub Namespace + CLI/Homebrew highest**, **contextual crates/Go medium**, **PyPI/npm & Domains lowest (opt-in)**.

| Dimension | Max Pts | Criteria & Tiers |
| :--- | :--- | :--- |
| **1. GitHub Namespace & Overtakeability** | **30** | **Hard Gate:** `owner/<name>` must not already exist (`OWNED` = 0 pts, disqualify).<br>**Green (26–30):** `0` exact non-truncated matches (30), OR `max_stars <= 10`, OR all exact non-fork matches are stale `>730d` with `max_stars <= 50` (and `owner_handle.type != "Organization"`).<br>**Yellow (14–25):** Active `11–50★`, OR `51–500★` (including stale `<=500★`), OR `Organization` handle with `max_stars <= 50`, OR `truncated == true`. Inspect descriptions for domain overlap.<br>**Red (0–13):** Any exact non-fork match with `stars > 500`. |
| **2. Repo, CLI & Homebrew Ergonomics** | **25** | **Repo slug (10):** `5–11` chars clean lowercase, zero hyphens, passes the spoken "radio test" (heard once, spelled cleanly).<br>**CLI / Brew / Hosting Fit (15):** `0` `$PATH`/builtin/POSIX/Homebrew collisions (hard fail for `cli` unless a clean bonus binary/alias is designated; `hybrid` gates on designated CLI; `web`/`lib`/`skill` evaluates `<name>.rudbase.com` & import cleanliness) + typing comfort + clean tab-completion prefix. |
| **3. Linguistic Craft & Anti-Slop** | **25** | **Two-Layer Hook (10):** Clear domain hint + memorable wit, homage, craft metaphor, or clean backronym.<br>**Anti-Slop Purity (10):** Zero hard-banned clichés/Latin-Greek/hyphens; passes Swap Test & Coffee-Shop Test (`-ify`/`-ly` incur a **-6 pt** soft penalty unless genuinely clever).<br>**Phonetic Polish (5):** Natural cadence aloud and crisp `github.com/<owner>/<name>` look. |
| **4. Distinctiveness & Ecosystem Fit** | **20** | **Contextual Registry Clearance (10):** Clean on active project registries (`crates.io` / `go` when Rust/Go; opt-in `pypi` / `npm` when requested; full 10 pts if self-hosted/local with no registry target).<br>**Tone, Searchability & Longevity (10):** Fits project seriousness, findable without drowning in homonyms, ages cleanly. |
| **Domain Availability (Opt-In Only)** | **+0** | **Excluded from default 100 pts** (default assumes `<name>.rudbase.com`). Used strictly as a tiebreaker when user explicitly opts in (`--domains`). |

### Disqualifiers & Collision Policy

- **Automatic Disqualifiers:** `OWNED` (`owner/<name>` exists), unmitigated `HARD` primary CLI collision, hard-banned AI-slop / creative hyphen / pretentious Latin-Greek, or active same-domain competitor with strong traction.
- **Unrelated-Domain Caveat:** Avoid `YELLOW`/`RED` collisions even in unrelated domains by default. Tolerate an unrelated-domain collision **only if the name is a 10/10 conceptual fit**, and display an **explicit warning** noting the existing repo's stars, recency, and domain in Stage 6.
