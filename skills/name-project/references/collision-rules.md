# Collision Rules, Endpoints, and `scripts/check.py` Contract

Reference guide for deterministic collision checks in `name-project`. Follows the priority order:
**1. GitHub Namespace & Overtakeability** -> **2. CLI Binary & Homebrew** -> **3. Contextual Registries** -> **4. Opt-in Domains**.

---

## 1. GitHub Overtakeability Tiers & Unrelated-Domain Caveat

Deterministic tier rules applied by `scripts/check.py` (using non-fork exact repo matches where `repo.name.lower() == candidate.lower()`, excluding `<owner>/<candidate>`):

| `github.tier` | Deterministic Rule | Interpretation |
| :--- | :--- | :--- |
| **`OWNED`** | `<owner>/<candidate>` already exists (public or private when authenticated). | **Hard gate fail.** Do not propose a name you already own unless vetting an existing repo (`owned_is_private` flags private repos in-session only). |
| **`GREEN`** | Not `OWNED`; `owner_handle.type != "Organization"`; and (`exact_count == 0` non-truncated, **or** `max_stars <= 10`, **or** all exact non-fork matches are stale `>730` days with `max_stars <= 50`). | Clean or easily overtakeable. Inactive `User` handles (`<=10★` repos) keep `GREEN` with `owner_handle.taken` surfaced informatively. |
| **`YELLOW`** | Not `OWNED`/`RED`; active (`<=730d`) exact match in `11..50★`, **or** any exact match in `51..500★`, **or** `owner_handle.type == "Organization"` (with `max_stars <= 50`), **or** `truncated == true`. | Overtakeable with polish, or needs inspection. Check descriptions in `deep` mode for same-domain overlap. |
| **`RED`** | Any exact non-fork match with `stars > 500`. | **Hard collision by default.** (`deep` mode emits `all_stale` and repo descriptions so rare 10/10 exceptions can be judged manually.) |
| **`UNVERIFIED`** | Network failure, rate-limit exhaustion, or `--no-github`. | Cannot certify GitHub clearance; retry or pass `--wait-rate-limit` when unauthenticated. |

**Unrelated-domain caveat:** Even when an active `11..500★` (or stale `>500★`) exact repo sits in a completely unrelated domain (e.g., an old PHP CMS plugin vs a Rust CLI), **avoid colliding by default**. Only tolerate an unrelated-domain collision when the candidate is a true `10/10` fit, and explicitly flag the existing project in the final pick summary.

---

## 2. GitHub Query Strategy, Rate Limits, and Pitfalls

- **Why Best Match in `batch`:** GitHub's `sort:stars-desc` buries exact short-name matches (`2–3` chars like `z`, `hs`, `rg`, `pp`) beneath high-star substring matches (`hsweb-framework`, `hstr`). Default **Best Match** (`<name> in:name`, no `sort:stars-desc`) surfaces exact matches reliably and faster.
- **Quotes & parentheses quirks:** Quotes (`"bat" in:name`) do not remove substring noise. Parenthesized `(a OR b) in:name` is broken in GitHub Search; always repeat `<term> in:name`.
- **Authenticated path (primary — GraphQL):**
  - Resolves token from `GH_TOKEN`, `GITHUB_TOKEN`, or `gh auth token`.
  - Uses GraphQL (`5,000 pts/hr`, `0` REST Search quota consumed): 1 paginated `viewer`/`repositoryOwner` query for all owned repos (handles >100 repos and detects private collisions), plus concurrent batches of **5 candidates** (`first: 25`, Best Match + `repositoryOwner`). Auto-splits on `HTTP 502/504`.
  - **`deep` mode:** Runs **3 passes** per finalist (`Best Match first:50` + `sort:stars-desc first:50` + `fork:true first:25`), deduplicates by `full_name`, populates `page_min_stars` from the `sort:stars-desc` pass, and issues a narrowed `stars:10..<page_min_stars>` retry if `exact_nonfork == 0` and `total_search_hits > 100`.
- **Tokenless fallback (unauthenticated):**
  - Uses `HEAD https://github.com/<owner>/<cand>` and `HEAD https://github.com/<cand>` (`0` API quota). Inspects `301`/`302` redirect targets so renamed own repos are not falsely flagged as `OWNED`, and guards against GitHub reserved routes (`settings`, `login`, `explore`, `pricing`, etc.). Cannot detect private repos without auth.
  - Uses REST `/search/repositories` (`10 req/min`) in `OR` batches of 5 (max 5 `OR`s = 6 terms per query). If `total_count > 100` and a batch member gets `0` exact hits (OR-batch masking), splits and re-queries that member individually up to `X-RateLimit-Remaining`.

---

## 3. CLI Binary & Homebrew Collisions (High Priority, Default On)

Every candidate name and optional CLI alias is checked across **4 deterministic layers** (`<20ms` warm; Homebrew ON by default unless `--no-brew`):

1. **Local `$PATH`:** Scans executable files/symlinks in `$PATH` and counts `prefix_siblings_count` (tab-completion prefix collisions).
2. **Shell Builtins & Keywords:** Static union of POSIX, `bash`, and `zsh` builtins/reserved words (e.g. `test`, `read`, `time`, `fc`, `r`, `print`, `which`, `type`, `jobs`, `kill`).
3. **Cross-OS POSIX / GNU / BSD / macOS Coreutils:** ~250 standard utilities (`ls`, `cat`, `dd`, `df`, `du`, `stat`, `tac`, `seq`, `open`, `pbcopy`, `say`, `sips`, `mdfind`, `defaults`, etc.) so Linux runs catch macOS hazards and vice versa.
4. **Homebrew + Dev CLIs:** 24h-cached bulk `https://formulae.brew.sh/api/formula.json` (`name`, `aliases`, `oldnames`) and `cask.json` (`token`, `old_tokens`), plus ~100 popular unaliased dev CLIs whose binary differs from the formula name or sits outside Brew (`rg`, `fd`, `bat`, `btm`, `delta`, `jq`, `yq`, `fzf`, `uv`, `ruff`, `jj`, `eza`, `z`, `hx`, `agy`, `claude`, `codex`, `just`, `mise`, `atuin`, `xh`, etc.).

**Severity & `--surface` Disqualification Rules:**
- `HARD`: Layer 1–3 hit (`$PATH`, builtin, POSIX/coreutils).
- `ECOSYSTEM`: Layer 4 hit (Homebrew formula/alias/cask or curated dev CLI).
- `CLEAN`: No hits across all 4 layers.
- Disqualification by `--surface`:
  - `web`, `lib`, `skill`: `cli.*` is **informational only** (never disqualifies).
  - `cli` (default): `cli.name == HARD` disqualifies (`cli_hard_collision`) unless a clean (non-`HARD`) alias was provided (`repo_cli_hard_collision_alias_clean` warning). `cli.name == ECOSYSTEM` emits a non-disqualifying warning (`cli_ecosystem_collision`).
  - `hybrid`: When explicit alias(es) are passed (e.g., `groovie:grooviectl`), `HARD` gating checks the alias(es) rather than `cli.name`.
  - Alias collisions never drop the repo name automatically in batch mode so backup aliases can be swapped.

---

## 4. Contextual Registries & Opt-In Domains

| Scope | Activation | Endpoint & Normalization Quirks |
| :--- | :--- | :--- |
| **Homebrew (`brew`)** | **Default ON** (`--no-brew` to disable) | Bulk `formula.json` + `cask.json` (gzip, ~300ms cold, 24h cache) or `/api/{formula,cask}/<name>.json`. |
| **crates.io (`crates`)** | Contextual for Rust (`--registries crates`) | `GET https://crates.io/api/v1/crates/<name>`. **Always requires descriptive `User-Agent`**; `-` and `_` share one namespace (`crate.id`); keep concurrency `<= 2`. |
| **Go (`go`)** | Contextual for Go (`--registries go`) | `pkg.go.dev/search?q=<name>` exact package-tail/cmd check + `proxy.golang.org/<escaped>/@latest` (`!lower` uppercase escaping mandatory; do not use `@v/list` because untagged GitHub repos return `200` empty body). |
| **PyPI (`pypi`)** | **Opt-in** (`--registries pypi`) | PEP 503 normalize `re.sub(r"[-_.]+", "-", name).lower()`. Batch `HEAD /simple/<norm>/` (`Accept: application/vnd.pypi.simple.v1+json`); deep `GET /pypi/<norm>/json`. |
| **npm (`npm`)** | **Opt-in** (`--registries npm`) | Batch `HEAD registry.npmjs.org/<name>`; deep `GET` (catches `0.0.1-security` holding packages). |
| **Domains (`--domains`)** | **Opt-in ONLY** (default assumes `<name>.rudbase.com`, rarely `*.rudyorre.com`) | **Never rely on `rdap.org` for `.io`/`.sh`/`.co`/`.me`** (`rdap.org` returns `404 No RDAP service is available` even for registered domains). `check.py` uses direct IANA RDAP (`com`, `net`, `org`, `dev`, `app`, `xyz`), Identity Digital RDAP strictly for `ai`, `io`, `sh`, `me`, `tools` with custom `User-Agent` (default Python UA triggers Cloudflare `1010`, and unlisted TLDs like `.co` return false `404`), and TCP:43 WHOIS fallback (`whois.registry.co` for `.co`, `whois.iana.org` referral, `3s` timeout -> `unknown` if blocked). |

---

## 5. `scripts/check.py` CLI Flags & JSON Schema v1

```text
# Batch mode (20-30 candidates in <15s; cached in ${XDG_CACHE_HOME:-$HOME/.cache}/name-project)
check.py [--json] [--owner LOGIN] [--surface cli|web|lib|skill|hybrid]
         [--aliases a,b] [--registries crates,go,pypi,npm,brew]
         [--domains com,dev,sh,io,app] [--no-github] [--no-brew]
         [--no-cache] [--wait-rate-limit] [--stdin] <cand[:alias1,alias2] ...>

# Deep-dive mode (1-3 finalists; 3-pass GH + fork check + descriptions + registry metadata)
check.py deep [--json] [same options] <finalist[:alias1,alias2] ...>
```

- `--stdin` accepts JSONL (`{"name": "groovie", "aliases": ["grooviectl"]}`) or whitespace lines (`groovie grooviectl`).
- `--aliases a,b` applies to single/deep checks or merges into positional candidates; `cand:alias1,alias2` handles per-candidate aliases in batch runs.

**JSON Output (`schema_version: "1"`):**
```json
{
  "schema_version": "1",
  "mode": "batch | deep",
  "surface": "cli | web | lib | skill | hybrid",
  "owner": "rudyorre",
  "auth_mode": "graphql | unauthenticated | disabled",
  "elapsed_ms": 5420,
  "cache_dir": "/home/user/.cache/name-project",
  "results": [
    {
      "name": "example",
      "overall_tier": "OWNED | GREEN | YELLOW | RED | UNVERIFIED",
      "disqualified_reasons": [],
      "warnings": [],
      "github": {
        "tier": "GREEN",
        "owned_by_user": false,
        "owned_is_private": false,
        "owner_handle": {"login": null, "type": null, "taken": false},
        "total_search_hits": 0,
        "exact_count": 0,
        "max_stars": 0,
        "all_stale": false,
        "page_min_stars": null,
        "truncated": false,
        "exact_matches": [],
        "forks_checked": false,
        "error": null
      },
      "cli": {
        "name": {"token": "example", "severity": "CLEAN", "hits": [], "prefix_siblings_count": 0},
        "aliases": []
      },
      "registries": {
        "crates": {"status": "available | taken | unknown | error", "detail": null, "url": "..."}
      },
      "domains": {
        "dev": {"domain": "example.dev", "status": "available | taken | unknown", "method": "rdap | whois", "detail": null}
      }
    }
  ]
}
```
