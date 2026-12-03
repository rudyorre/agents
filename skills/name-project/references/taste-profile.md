# Default Taste Profile (Editable Preset)

> **Editable Preset:** This file encodes the repo author's default naming calibration (**Lowercase Craft & Dry Wit**). It is **not** a hard rulebook: forks of `rudyorre/agents` can swap this file in one edit, and users can override any bias mid-session (e.g. `style: serious`, `style: unix-minimal`, `check .dev`, `also check pypi`).

---

## 1. Aesthetic Center of Gravity

- **Sweet spot:** `6–11` characters, `2–3` syllables, lowercase-native (`github.com/<owner>/<name>` reads cleanly without CamelCase).
- **Voice:** Low-ego, concrete, dryly witty, and immediately pronounceable. Prefers an everyday English word with a sharp double-take or a clever homage riff over grandiose branding.
- **Hard aesthetic nos:** Zero AI/SaaS slop (`Nexus`, `Flow`, `Pulse`, `Forge`, `Craft`, `Pilot`, `Lumina`, `Aether`), zero hyphens in creative project names, zero pretentious Latin/Greek roots, zero vowel-dropped startup spellings (`Trackr`). `-ify` and `-ly` are strongly discouraged unless an authentic pun earns a rare exception.
- **Welcome moves:** Pronounceable acronyms/backronyms (Lens #9) when they sound like natural words, `CLI == repo` by default, and an optional bonus CLI name/alias (`grooviectl`, or a short alias) only when ergonomics genuinely merit one.

---

## 2. Public Portfolio Exemplars (Calibration Anchors)

### Creative Standalone Tools & Apps

| Name | Surface | Why It Works |
| :--- | :--- | :--- |
| `hearsay` | CLI + MCP | Everyday idiom made literal ("everything your coding agents said" = hear + say); 7c, clean `CLI == repo` |
| `tensorfaux` | Library | Phonetic subversion (`TensorFlow` -> `faux`); self-aware wit announces "lightweight facsimile" in one breath |
| `autofit` | Web + Go binary | Earned homage (`autoresearch` / `automon`) + dual-sense `fit` (physical fitness + ML objective fit) |
| `monkeystyle` | CSS lib + CLI + web | Preserves anchor (`monkey-` from Monkeytype) and puns `-type` -> `-style` (stylesheets) |
| `pregravity` | Daemon + CLI | Prefix inversion (`Anti-` -> `pre-`), naming exact workflow layer before Antigravity |
| `protopeek` | Web app | Alliterative clipped noun + tactile verb (`proto` + `peek`), stripping ceremony off binary protobuf inspection |
| `groovie` / `grooviectl` | Desktop app + CLI | Phonetic mood riff (`Govee` -> `groovie`) for ambient lights; desktop owns root name, companion CLI takes `-ctl` |
| `sideline` | App | Domain-native double meaning (watching sports on the sideline / side-project) |
| `burnoff` | Tooling | Visceral industrial phrasal noun turning expiring weekly quota into productive surplus disposal |

### Intentionally Plain / Descriptive Repos (Stage 0 Boundary — Do Not Over-Brand)

Keep names plain and descriptive (suggesting 2–3 descriptive slugs before any creative brainstorm) when a project is:

- **Meta-infra & identity:** `dotfiles`, `agents`, `rudyorre`, `rudyorre.com`, `rudbase`
- **Throwaway sandboxes:** `scratch`, `scratch2` (or `*-test` experiments)
- **Coursework & study archives:** `CS-31`, `Stats-101C`, `CS188-Projects-2023Winter`
- **Forks, templates & ecosystem plugins:** `action-coverage-report-md` (`action-*`), `pytest-*`, `homebrew-*`, starter templates

Reserve creative branding for standalone tools, CLIs, daemons, libraries, and web apps (`*.rudbase.com`).

*Evolution note:* Earlier projects leaned on literal/hackathon suffixes (`dashviz`, `greetbot`, `chatbot.ai`); current taste strongly favors unadorned, lowercase-natural names.

---

## 3. Hosting, Registry & Collision Defaults

- **Hosting default (99% case):** Assume web deployments live at **`<name>.rudbase.com`** (e.g. `protopeek.rudbase.com`, `monkeystyle.rudbase.com`) or GitHub Pages. Reserve `*.rudyorre.com` only for rare special cases. **Skip standalone domain shopping** (`.com`, `.dev`, `.sh`, `.io`, `.app`) unless the user explicitly asks.
- **Default checks:** GitHub namespace + overtakeability (`<=10★` or stale `>730d` `<=50★` Green, `11–500★` Yellow, `>500★` Red) and **CLI + Homebrew** (`--no-brew` to disable).
- **Contextual checks:** Enable `crates.io` automatically for Rust projects and `go` (`proxy.golang.org` / `pkg.go.dev`) for Go projects.
- **Strictly opt-in checks:** `pypi`, `npm`, and standalone `--domains`.

---

## 4. Default Lens Weighting & Session Overrides

In Round 1, always keep breadth (**>=6 of 9 lenses**). Use these preferences purely as soft tiebreakers when ranking top survivors:

- **Naturally favored lenses:** Idiom & Double-Meaning (#1), Homage & Phonetic Riff (#2), Tactile Verb-Noun (#4), Playful Misdirection (#8), and Pronounceable Acronyms (#9).
- **Easy mid-session overrides:**
  - `style: unix-minimal` -> shift toward Lenses #6 & #7 (`2–5` char lowercase shell speed).
  - `style: serious` -> shift toward Lenses #3, #5 & #6 (`caddy`, `plumb`, `delta`, `mise`; drop jokes).
  - `style: brandable` -> prioritize crisp 1–2 word standalone names + enable `--domains com,dev`.
  - `go plain` -> revert to Stage 0 descriptive slugging (`action-*`, `*-playground`).
