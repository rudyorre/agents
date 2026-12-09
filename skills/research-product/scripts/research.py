#!/usr/bin/env python3
"""Token-saving product research helper (Python 3 stdlib only).

Subcommands:
  search <query> [--sources hn,github,ifixit] [--limit N] [--json]
      Query official, zero-auth public APIs in parallel (Hacker News Algolia,
      GitHub FOSS repos, iFixit repairability scores & repair guides).
  car <year> <make> <model> [--limit N] [--json]
      Aggregate NHTSA recalls and owner complaints by component.
  tco [--years N] [--uses-per-year U] --option "name=...,upfront=..." ... [--json]
      Deterministic Total Cost of Ownership (TCO) and break-even calculator.
  links <query> [--category CAT] [--json]
      Generate clickable community, sold-comp, price-history, and secondhand URLs.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime as dt
import json
import math
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "research-product/0.1 (https://github.com/rudyorre/agents)"
HTTP_TIMEOUT_SEC = 8.0
VALID_SOURCES = ("hn", "github", "ifixit")
VALID_CATEGORIES = (
    "general", "hobby", "outdoor", "tech", "car", "appliance", "furniture", "software",
)


def fetch_json(url: str, headers: dict[str, str] | None = None, timeout: float = HTTP_TIMEOUT_SEC) -> Any:
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _github_token() -> str | None:
    for env in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(env):
            return os.environ[env]
    if shutil.which("gh"):
        try:
            res = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
    return None


def parse_hn(data: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    hits = data.get("hits") or []
    # Prefer stories with discussion; fall back to all hits if none qualify.
    discussed = [h for h in hits if (h.get("num_comments") or 0) >= 3]
    pool = discussed if discussed else hits
    out = []
    for h in pool[:limit]:
        oid = h.get("objectID") or ""
        created = (h.get("created_at") or "")[:10]
        out.append({
            "title": h.get("title") or h.get("story_title") or "",
            "points": h.get("points") or 0,
            "comments": h.get("num_comments") or 0,
            "date": created,
            "hn_url": f"https://news.ycombinator.com/item?id={oid}" if oid else None,
            "url": h.get("url"),
        })
    return out


def query_hn(query: str, limit: int) -> dict[str, Any]:
    q = urllib.parse.urlencode({"query": query, "tags": "story", "hitsPerPage": max(limit * 2, 10)})
    data = fetch_json(f"https://hn.algolia.com/api/v1/search?{q}")
    return {"ok": True, "items": parse_hn(data, limit)}


def parse_github(data: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    out = []
    for item in (data.get("items") or [])[:limit]:
        lic = item.get("license") or {}
        out.append({
            "repo": item.get("full_name"),
            "stars": item.get("stargazers_count", 0),
            "license": lic.get("spdx_id") if isinstance(lic, dict) else None,
            "pushed_at": (item.get("pushed_at") or "")[:10],
            "archived": bool(item.get("archived")),
            "description": (item.get("description") or "")[:180],
            "url": item.get("html_url"),
        })
    return out


def query_github(query: str, limit: int) -> dict[str, Any]:
    q = urllib.parse.urlencode({"q": query, "sort": "stars", "order": "desc", "per_page": limit})
    headers = {"Accept": "application/vnd.github+json"}
    token = _github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = fetch_json(f"https://api.github.com/search/repositories?{q}", headers=headers)
    return {"ok": True, "total_count": data.get("total_count", 0), "items": parse_github(data, limit)}


def query_ifixit(query: str, limit: int) -> dict[str, Any]:
    encoded = urllib.parse.quote(query)
    cat_data = fetch_json(f"https://www.ifixit.com/api/2.0/search/{encoded}?filter=category&limit={limit}")
    results = cat_data.get("results") or []
    items: list[dict[str, Any]] = []

    def enrich(hit: dict[str, Any]) -> dict[str, Any]:
        title = hit.get("title") or hit.get("display_title") or ""
        entry: dict[str, Any] = {
            "device": title,
            "repairability_score": None,
            "guides_count": None,
            "parts_count": None,
            "url": hit.get("url"),
        }
        if title:
            try:
                meta = fetch_json(f"https://www.ifixit.com/api/2.0/wikis/CATEGORY/{urllib.parse.quote(title)}")
                entry["repairability_score"] = meta.get("repairability_score")
                entry["guides_count"] = len(meta.get("guides") or [])
                entry["parts_count"] = len(meta.get("parts") or [])
            except Exception:
                pass
        return entry

    if results:
        top = results[: min(limit, 4)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(top)) as pool:
            items = list(pool.map(enrich, top))
    else:
        guide_data = fetch_json(f"https://www.ifixit.com/api/2.0/search/{encoded}?filter=guide&limit={limit}")
        for g in (guide_data.get("results") or [])[:limit]:
            items.append({
                "guide": g.get("title") or g.get("display_title") or "",
                "url": g.get("url"),
            })
    return {"ok": True, "items": items}


def run_search(query: str, sources: list[str], limit: int) -> dict[str, Any]:
    dispatch = {"hn": query_hn, "github": query_github, "ifixit": query_ifixit}
    out: dict[str, Any] = {"query": query, "results": {}}

    def call(src: str) -> tuple[str, dict[str, Any]]:
        try:
            return src, dispatch[src](query, limit)
        except urllib.error.HTTPError as exc:
            return src, {"ok": False, "error": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return src, {"ok": False, "error": str(exc)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(sources)) as pool:
        for src, payload in pool.map(call, sources):
            out["results"][src] = payload
    return out


def parse_nhtsa_recalls(data: dict[str, Any], limit: int) -> dict[str, Any]:
    rows = data.get("results") or []
    items = []
    for r in rows[:limit]:
        summary = " ".join((r.get("Summary") or "").split())
        if len(summary) > 220:
            summary = summary[:217].rstrip() + "..."
        items.append({
            "campaign": r.get("NHTSACampaignNumber"),
            "date": r.get("ReportReceivedDate"),
            "component": r.get("Component"),
            "park_it": bool(r.get("parkIt")),
            "park_outside": bool(r.get("parkOutSide")),
            "summary": summary,
        })
    return {
        "ok": True,
        "count": data.get("Count", len(rows)),
        "park_it_count": sum(1 for r in rows if r.get("parkIt")),
        "park_outside_count": sum(1 for r in rows if r.get("parkOutSide")),
        "items": items,
    }


def parse_nhtsa_complaints(data: dict[str, Any], limit: int) -> dict[str, Any]:
    rows = data.get("results") or []
    comp_counts: collections.Counter[str] = collections.Counter()
    crashes = fires = injuries = deaths = 0
    for r in rows:
        if r.get("crash"):
            crashes += 1
        if r.get("fire"):
            fires += 1
        injuries += int(r.get("numberOfInjuries") or 0)
        deaths += int(r.get("numberOfDeaths") or 0)
        for comp in (r.get("components") or "").split(","):
            name = comp.strip()
            if name:
                comp_counts[name] += 1
    return {
        "ok": True,
        "count": data.get("count", len(rows)),
        "crashes": crashes,
        "fires": fires,
        "injuries": injuries,
        "deaths": deaths,
        "top_components": [{"component": c, "count": n} for c, n in comp_counts.most_common(limit)],
    }


def run_car(year: int, make: str, model: str, limit: int) -> dict[str, Any]:
    max_year = dt.date.today().year + 2
    if year < 1950 or year > max_year:
        raise ValueError(f"year must be between 1950 and {max_year}")
    q = urllib.parse.urlencode({"make": make, "model": model, "modelYear": year})
    urls = {
        "recalls": f"https://api.nhtsa.gov/recalls/recallsByVehicle?{q}",
        "complaints": f"https://api.nhtsa.gov/complaints/complaintsByVehicle?{q}",
    }
    parsers = {"recalls": parse_nhtsa_recalls, "complaints": parse_nhtsa_complaints}

    def call(kind: str) -> tuple[str, dict[str, Any]]:
        try:
            return kind, parsers[kind](fetch_json(urls[kind]), limit)
        except urllib.error.HTTPError as exc:
            # NHTSA returns 400 when a make/model/year combo has zero records.
            if exc.code == 400:
                return kind, {"ok": True, "count": 0, "items": [] if kind == "recalls" else None,
                              "top_components": [] if kind == "complaints" else None}
            return kind, {"ok": False, "error": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return kind, {"ok": False, "error": str(exc)}

    out: dict[str, Any] = {"vehicle": {"year": year, "make": make, "model": model}}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for kind, payload in pool.map(call, ("recalls", "complaints")):
            out[kind] = {k: v for k, v in payload.items() if v is not None}
    return out


def parse_option_spec(spec: str) -> dict[str, Any]:
    """Parse 'name=Foo,upfront=200,annual=20,monthly=0,resale=80,lifespan=5'."""
    fields: dict[str, str] = {}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"Invalid option token '{part}' (expected key=value)")
        k, v = part.split("=", 1)
        fields[k.strip().lower()] = v.strip()

    allowed = {"name", "upfront", "annual", "monthly", "resale", "lifespan"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unknown option field(s): {', '.join(sorted(unknown))}")
    if "name" not in fields or not fields["name"]:
        raise ValueError("Each --option requires name=...")

    def num(key: str, default: float | None = 0.0, positive: bool = False) -> float | None:
        if key not in fields:
            return default
        val = float(fields[key])
        if math.isnan(val) or math.isinf(val):
            raise ValueError(f"{key} must be finite")
        if positive and val <= 0:
            raise ValueError(f"{key} must be > 0")
        if not positive and val < 0:
            raise ValueError(f"{key} must be >= 0")
        return val

    upfront = num("upfront", 0.0)
    annual = num("annual", 0.0)
    monthly = num("monthly", 0.0)
    resale = num("resale", 0.0)
    lifespan = num("lifespan", None, positive=True)
    return {
        "name": fields["name"],
        "upfront": upfront,
        "annual_recurring": round((annual or 0.0) + (monthly or 0.0) * 12.0, 2),
        "resale": resale,
        "lifespan": lifespan,
    }


def _cumulative_spend(opt: dict[str, Any], t_years: float) -> float:
    """Gross cash spent through t_years (replacement at t = k * lifespan)."""
    life = opt["lifespan"]
    if life is not None and t_years > 0:
        # At t=0 you buy unit 1; at t=life you buy unit 2, etc.
        units = int(math.floor(round(t_years / life, 9))) + 1
    else:
        units = 1
    return opt["upfront"] * units + opt["annual_recurring"] * t_years


def compute_break_even(a: dict[str, Any], b: dict[str, Any], max_years: float = 25.0) -> dict[str, Any]:
    """Find when the higher-upfront option catches up to the lower-upfront option."""
    if a["upfront"] < b["upfront"]:
        cheap, pricey = a, b
    elif b["upfront"] < a["upfront"]:
        cheap, pricey = b, a
    else:
        # Equal upfront: compare ongoing effective annual cost.
        ra = a["annual_recurring"] + (a["upfront"] / a["lifespan"] if a["lifespan"] else 0.0)
        rb = b["annual_recurring"] + (b["upfront"] / b["lifespan"] if b["lifespan"] else 0.0)
        if abs(ra - rb) < 1e-9:
            return {"pair": [a["name"], b["name"]], "status": "tie"}
        winner = a["name"] if ra < rb else b["name"]
        return {"pair": [a["name"], b["name"]], "status": "always_cheaper", "cheaper": winner}

    # Exact closed-form when neither option replaces within max_years.
    no_replace = (
        (cheap["lifespan"] is None or cheap["lifespan"] > max_years)
        and (pricey["lifespan"] is None or pricey["lifespan"] > max_years)
    )
    if no_replace:
        delta_upfront = pricey["upfront"] - cheap["upfront"]
        delta_rate = cheap["annual_recurring"] - pricey["annual_recurring"]
        if delta_rate <= 0:
            return {"pair": [a["name"], b["name"]], "status": "never_breaks_even", "cheaper": cheap["name"]}
        years = delta_upfront / delta_rate
        return {
            "pair": [a["name"], b["name"]],
            "status": "breaks_even",
            "higher_upfront": pricey["name"],
            "lower_upfront": cheap["name"],
            "break_even_years": round(years, 2),
            "break_even_months": round(years * 12.0, 1),
        }

    # Discrete replacement case: ensure higher-upfront actually has a lower long-run rate.
    eff_cheap = cheap["annual_recurring"] + (cheap["upfront"] / cheap["lifespan"] if cheap["lifespan"] else 0.0)
    eff_pricey = pricey["annual_recurring"] + (pricey["upfront"] / pricey["lifespan"] if pricey["lifespan"] else 0.0)
    if eff_pricey >= eff_cheap - 1e-9:
        return {"pair": [a["name"], b["name"]], "status": "never_breaks_even", "cheaper": cheap["name"]}

    events: set[float] = {m / 12.0 for m in range(1, int(max_years * 12) + 1)}
    for opt in (cheap, pricey):
        life = opt["lifespan"]
        if life:
            k = 1
            while k * life <= max_years:
                events.add(round(k * life, 6))
                k += 1

    for t in sorted(events):
        if _cumulative_spend(pricey, t) <= _cumulative_spend(cheap, t) + 1e-9:
            return {
                "pair": [a["name"], b["name"]],
                "status": "breaks_even",
                "higher_upfront": pricey["name"],
                "lower_upfront": cheap["name"],
                "break_even_years": round(t, 2),
                "break_even_months": round(t * 12.0, 1),
            }
    return {"pair": [a["name"], b["name"]], "status": f"no_break_even_within_{int(max_years)}y", "cheaper": cheap["name"]}


def run_tco(options: list[dict[str, Any]], years: float, uses_per_year: float | None) -> dict[str, Any]:
    if years <= 0:
        raise ValueError("years must be > 0")
    if uses_per_year is not None and uses_per_year <= 0:
        raise ValueError("uses-per-year must be > 0")

    rows = []
    for opt in options:
        life = opt["lifespan"]
        units = int(math.ceil(round(years / life, 9))) if life else 1
        gross_upfront = opt["upfront"] * units
        gross_recurring = opt["annual_recurring"] * years
        net_tco = gross_upfront + gross_recurring - opt["resale"]
        annualized = net_tco / years
        entry: dict[str, Any] = {
            "name": opt["name"],
            "units_bought": units,
            "gross_spend": round(gross_upfront + gross_recurring, 2),
            "resale": round(opt["resale"], 2),
            "net_tco": round(net_tco, 2),
            "per_year": round(annualized, 2),
            "per_month": round(annualized / 12.0, 2),
        }
        if uses_per_year:
            entry["per_use"] = round(net_tco / (years * uses_per_year), 2)
        rows.append(entry)

    rows.sort(key=lambda r: r["net_tco"])
    break_evens = []
    for i in range(len(options)):
        for j in range(i + 1, len(options)):
            be = compute_break_even(options[i], options[j], max_years=max(years * 2.0, 25.0))
            if uses_per_year and be.get("break_even_years") is not None:
                be["break_even_uses"] = round(be["break_even_years"] * uses_per_year, 1)
            break_evens.append(be)

    return {
        "horizon_years": years,
        "uses_per_year": uses_per_year,
        "ranked_options": rows,
        "break_evens": break_evens,
    }


def run_links(query: str, category: str) -> dict[str, Any]:
    q = urllib.parse.quote_plus(query)
    q_path = urllib.parse.quote(query)
    links: dict[str, str] = {
        "reddit_bifl": f"https://www.reddit.com/r/BuyItForLife/search/?q={q}&restrict_sr=1&sort=relevance",
        "reddit_all": f"https://www.reddit.com/search/?q={q}&sort=relevance",
        "ebay_sold_comps": f"https://www.ebay.com/sch/i.html?_nkw={q}&LH_Sold=1&LH_Complete=1",
        "slickdeals": f"https://slickdeals.net/newsearch.php?q={q}&searcharea=deals&searchin=first",
        "camelcamelcamel": f"https://camelcamelcamel.com/search?sq={q}",
        "fb_marketplace": f"https://www.facebook.com/marketplace/search/?query={q_path}",
    }
    extras: dict[str, dict[str, str]] = {
        "hobby": {
            "geartrade": f"https://www.geartrade.com/search?q={q}",
            "sidelineswap": f"https://sidelineswap.com/shop?q={q}",
            "rei_resupply": f"https://www.rei.com/used/shop/all?query={q}",
            "reverb": f"https://reverb.com/marketplace?query={q}",
        },
        "outdoor": {
            "rei_resupply": f"https://www.rei.com/used/shop/all?query={q}",
            "geartrade": f"https://www.geartrade.com/search?q={q}",
            "outdoorgearlab": f"https://www.outdoorgearlab.com/search?q={q}",
        },
        "tech": {
            "rtings": f"https://www.rtings.com/search?q={q}",
            "swappa": f"https://swappa.com/search?q={q}",
            "backmarket": f"https://www.backmarket.com/en-us/search?q={q}",
            "ifixit": f"https://www.ifixit.com/Search?query={q}",
        },
        "car": {
            "autotempest": f"https://www.autotempest.com/results?make_kw={q}",
            "cargurus": f"https://www.cargurus.com/Cars/inventorylisting/viewDetailsFilterViewInventoryListing.action?keyword={q}",
            "reddit_whatcar": f"https://www.reddit.com/r/whatcarshouldibuy/search/?q={q}&restrict_sr=1",
        },
        "appliance": {
            "reddit_appliances": f"https://www.reddit.com/r/Appliances/search/?q={q}&restrict_sr=1",
            "rtings": f"https://www.rtings.com/search?q={q}",
            "yale_appliance_blog": f"https://blog.yaleappliance.com/?s={q}",
        },
        "furniture": {
            "reddit_furniture": f"https://www.reddit.com/r/BuyItForLife/search/?q={q}+furniture&restrict_sr=1",
            "aptdeco": f"https://www.aptdeco.com/catalog?search={q}",
        },
        "software": {
            "alternativeto": f"https://alternativeto.net/browse/search/?q={q}",
            "reddit_selfhosted": f"https://www.reddit.com/r/selfhosted/search/?q={q}&restrict_sr=1",
            "hn_search": f"https://hn.algolia.com/?q={q}",
        },
    }
    if category in extras:
        links.update(extras[category])
    return {"query": query, "category": category, "links": links}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="Query HN, GitHub, and iFixit public APIs")
    p_search.add_argument("query")
    p_search.add_argument("--sources", default="hn,ifixit", help="Comma-separated: hn,github,ifixit")
    p_search.add_argument("--limit", type=int, default=5)
    p_search.add_argument("--json", action="store_true", help="Output JSON (default is JSON)")

    p_car = sub.add_parser("car", help="Query NHTSA recalls and owner complaints")
    p_car.add_argument("year", type=int)
    p_car.add_argument("make")
    p_car.add_argument("model")
    p_car.add_argument("--limit", type=int, default=8)
    p_car.add_argument("--json", action="store_true")

    p_tco = sub.add_parser("tco", help="Compute multi-year TCO and pairwise break-even")
    p_tco.add_argument("--years", type=float, default=5.0)
    p_tco.add_argument("--uses-per-year", type=float, default=None)
    p_tco.add_argument(
        "--option", action="append", required=True,
        help="Repeatable key=value spec: name=...,upfront=...,annual=...,monthly=...,resale=...,lifespan=...",
    )
    p_tco.add_argument("--json", action="store_true")

    p_links = sub.add_parser("links", help="Generate community, sold-comp, and marketplace URLs")
    p_links.add_argument("query")
    p_links.add_argument("--category", choices=VALID_CATEGORIES, default="general")
    p_links.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "search":
            sources = [s.strip().lower() for s in args.sources.split(",") if s.strip()]
            bad = [s for s in sources if s not in VALID_SOURCES]
            if not sources or bad:
                parser.error(f"Invalid --sources {bad}; choose from {', '.join(VALID_SOURCES)}")
            result = run_search(args.query, sources, max(1, min(args.limit, 15)))
        elif args.cmd == "car":
            result = run_car(args.year, args.make, args.model, max(1, min(args.limit, 20)))
        elif args.cmd == "tco":
            opts = [parse_option_spec(s) for s in args.option]
            result = run_tco(opts, args.years, args.uses_per_year)
        elif args.cmd == "links":
            result = run_links(args.query, args.category)
        else:
            parser.error("Unknown subcommand")
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
