#!/usr/bin/env python3
"""The Marketplace agent skill's tool: the negotiator's rules, pickups, price drops, sales,
bundles, flips and the house scan. Plain Python 3.9+, nothing to install.

Everything it keeps is in ~/.local/share/marketplace/ (or the folder in $MARKETPLACE_HOME):
  seller.md         your rules: pickup spot, free times, payment, holds, price drops, autopilot
  items.md          your items: list price, lowest (private), status, when listed
  deals.json        every buyer the negotiator has talked to, and where each deal stands
  sales.csv         everything you sold
  buyer-times.csv   when buyers wrote (no names), for the best time to post

  python3 market.py status                        what's set up, what's missing
  python3 market.py items                         your items
  python3 market.py item "Beats Studio3" --list 70 --lowest 50 --status listed --listed 2026-12-17
  python3 market.py rule "Shipping" "no"          set one rule in seller.md
  python3 market.py plan inbox.json               the negotiator: the next move for every buyer
  python3 market.py check 2 "I could do $65..."   the safety check on reply 2, before it's sent
  python3 market.py sent 2                        record that reply 2 went out
  python3 market.py report                        what this pass sent, what's waiting, what needs you
  python3 market.py deals                         every buyer and where each deal stands
  python3 market.py fell-through "Beats"          the buyer didn't come: free it for the backups
  python3 market.py slots                         your next free pickup times
  python3 market.py pickup --item Beats --buyer "Dana M." --when "2026-12-18 18:30"
  python3 market.py relist                        price drops due on your plan
  python3 market.py sold --item Beats --price 65  log a sale
  python3 market.py sales                         what you've sold and made
  python3 market.py bundle "Kids books" --items "Book A" "Book B" "Book C"
  python3 market.py flip --buy 40 --sold 120 135 110
  python3 market.py flips found.txt               rank a list of possible flips
  python3 market.py worth scan.txt                the house scan: what's worth selling

Set MARKETPLACE_NOW="2026-12-17 09:30" to pretend it's another time (for testing).
"""
import argparse
import csv
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

HOME = Path(os.environ.get("MARKETPLACE_HOME") or (Path.home() / ".local" / "share" / "marketplace")).expanduser()
SELLER = HOME / "seller.md"
ITEMS = HOME / "items.md"
DEALS = HOME / "deals.json"
SALES = HOME / "sales.csv"
TIMES = HOME / "buyer-times.csv"
RUNS = HOME / "runs"
LISTINGS = HOME / "listings"
PICKUPS = HOME / "pickups"

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
FULL_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
STOP_WORDS = {"a", "an", "the", "with", "and", "for", "of", "in", "on", "to", "used", "new", "like"}
BIG = ["couch", "sofa", "sectional", "dresser", "table", "bed", "mattress", "bookshelf", "bookcase",
       "cabinet", "wardrobe", "armoire", "futon", "recliner", "fridge", "refrigerator", "freezer", "washer",
       "dryer", "stove", "oven", "dishwasher", "treadmill", "elliptical", "piano", "grill", "patio",
       "trampoline", "crib", "desk", "tv stand", "hutch", "loveseat", "headboard", "bunk", "kayak",
       "mower", "home gym", "squat rack", "pool table", "hot tub", "shed", "armchair", "sideboard",
       "credenza", "bench", "vanity", "chest", "rug"]


class Problem(Exception):
    """A plain-words error for the user."""


# ---------------------------------------------------------------- money and rounding

PRICE_RE = re.compile(r"\$?\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?")


def money(text):
    if text is None or text == "":
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = PRICE_RE.search(str(text))
    if not m:
        return None
    return float(m.group(1).replace(",", "") + "." + (m.group(2) or "0"))


def usd(x):
    if x is None:
        return "-"
    if x < 0:
        return "-" + usd(-x)
    return f"${x:,.0f}" if abs(x - round(x)) < 0.005 else f"${x:,.2f}"


def step(price):
    """Buyer-friendly price steps: $1 under $20, $5 under $100, $10 under $500, $25 under $2,000, then $50."""
    for limit, size in ((20, 1), (100, 5), (500, 10), (2000, 25)):
        if price < limit:
            return size
    return 50


def nice_step(top, bottom):
    """The step for a haggle between two prices: smaller when the two are close."""
    s = step(top)
    for size in (50, 25, 10, 5, 1):
        if size > s:
            continue
        s = size
        if top - bottom >= 2 * size:
            break
    return s


def r_up(x, s):
    return math.ceil(x / s - 1e-9) * s


def r_down(x, s):
    return math.floor(x / s + 1e-9) * s


def r_near(x, s):
    return math.floor(x / s + 0.5) * s


def median(values):
    s = sorted(values)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def quantile(values, q):
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def trim(values):
    """Drop prices far outside the rest (only with 5 or more)."""
    if len(values) < 5:
        return list(values), []
    q1, q3 = quantile(values, 0.25), quantile(values, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [v for v in values if lo <= v <= hi], [v for v in values if v < lo or v > hi]


# ---------------------------------------------------------------- time

def machine_zone():
    real = os.path.realpath("/etc/localtime")
    if ZoneInfo and "zoneinfo/" in real:
        try:
            return ZoneInfo(real.split("zoneinfo/", 1)[1])
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo


def zone(seller=None):
    name = (seller or {}).get("tz") or os.environ.get("MARKETPLACE_TZ")
    if name and ZoneInfo:
        try:
            return ZoneInfo(name.strip())
        except Exception:
            pass
    return machine_zone()


def now_in(tz):
    fake = os.environ.get("MARKETPLACE_NOW")
    if fake:
        return parse_when(fake, tz)
    return datetime.now(tz)


def parse_when(text, tz):
    """'2026-12-18 18:30' or ISO -> aware datetime in tz. None if it can't be read."""
    if not text:
        return None
    text = str(text).strip().replace("T", " ")
    text = re.sub(r"(Z|[+-]\d\d:?\d\d)$", "", text).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def parse_day(text, today=None):
    if not text:
        return None
    text = str(text).strip()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        pass
    today = today or date.today()
    for fmt in ("%b %d", "%B %d", "%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            d = datetime.strptime(text, fmt)
            if "%Y" not in fmt:
                d = d.replace(year=today.year)
                if d.date() > today + timedelta(days=31):
                    d = d.replace(year=today.year - 1)
            return d.date()
        except ValueError:
            continue
    return None


def clock(minutes, ampm=True):
    h, m = divmod(int(minutes), 60)
    suffix = "am" if h < 12 or h == 24 else "pm"
    h12 = h % 12 or 12
    out = f"{h12}:{m:02d}" if m else f"{h12}"
    return f"{out} {suffix}" if ampm else out


def half(x):
    return "am" if x < 720 or x >= 1440 else "pm"


def span(a, b):
    """'6-9 pm', '9 am-1 pm'."""
    if half(a) == half(b) and a < b:
        return f"{clock(a, False)}-{clock(b)}"
    return f"{clock(a)}-{clock(b)}"


def day_label(d, today, full=True):
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    if (d - today).days < 7:
        return FULL_DAYS[d.weekday()] if full else DAYS[d.weekday()]
    return f"{DAYS[d.weekday()]} {d.strftime('%b')} {d.day}"


def fmt_dt(dt):
    return f"{DAYS[dt.weekday()]} {dt.strftime('%b')} {dt.day}, {clock(dt.hour * 60 + dt.minute)}"


# ---------------------------------------------------------------- free times

DAY_WORDS = {"mon": 0, "monday": 0, "mondays": 0, "tue": 1, "tues": 1, "tuesday": 1, "tuesdays": 1,
             "wed": 2, "weds": 2, "wednesday": 2, "wednesdays": 2, "thu": 3, "thur": 3, "thurs": 3,
             "thursday": 3, "thursdays": 3, "fri": 4, "friday": 4, "fridays": 4, "sat": 5, "saturday": 5,
             "saturdays": 5, "sun": 6, "sunday": 6, "sundays": 6}
RANGE_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|a|p)?\s*(?:-|–|—|to|until|till)\s*"
                      r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|a|p)?", re.I)
AFTER_RE = re.compile(r"after\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a|p)?", re.I)
PART_OF_DAY = {"anytime": (540, 1260), "any time": (540, 1260), "all day": (540, 1260), "mornings": (540, 720), "morning": (540, 720), "afternoons": (720, 1020),
               "afternoon": (720, 1020), "evenings": (1080, 1260), "evening": (1080, 1260),
               "nights": (1080, 1260), "night": (1080, 1260), "lunch": (720, 780)}


def days_in(text):
    text = text.lower()
    out = []
    if re.search(r"\bweekdays?\b|\bweek ?nights?\b", text):
        out += [0, 1, 2, 3, 4]
    if re.search(r"\bweekends?\b", text):
        out += [5, 6]
    if re.search(r"\b(every ?day|daily|any ?day|all week)\b", text):
        out += list(range(7))
    for a, b in re.findall(r"\b([a-z]{3,9})\s*(?:-|–|to|through|thru)\s*([a-z]{3,9})\b", text):
        if a in DAY_WORDS and b in DAY_WORDS:
            i, j = DAY_WORDS[a], DAY_WORDS[b]
            out += list(range(i, j + 1)) if i <= j else list(range(i, 7)) + list(range(0, j + 1))
    for word in re.findall(r"[a-z]+", text):
        if word in DAY_WORDS:
            out.append(DAY_WORDS[word])
    seen = []
    for d in out:
        if d not in seen:
            seen.append(d)
    return seen


def to_min(h, mi, ap):
    h, mi = int(h), int(mi or 0)
    if ap:
        ap = ap.lower()[0]
        if ap == "p" and h < 12:
            h += 12
        if ap == "a" and h == 12:
            h = 0
    return h * 60 + mi


def range_minutes(m):
    h1, m1, ap1, h2, m2, ap2 = m.groups()
    if ap2 and not ap1:
        a_try = to_min(h1, m1, ap2)
        b = to_min(h2, m2, ap2)
        a = a_try if a_try < b else to_min(h1, m1, None)
    else:
        a, b = to_min(h1, m1, ap1), to_min(h2, m2, ap2)
    if not ap1 and not ap2 and int(h1) <= 12 and int(h2) <= 12:
        if b <= a:
            b += 720
        elif int(h1) <= 7:
            a, b = a + 720, b + 720
    if b <= a:
        b = min(a + 180, 1440)
    return a, min(b, 1440)


def parse_free(spec):
    """'weekdays 18-21, sat 9-13' or 'weekday evenings, Saturday 9am-1pm' -> {weekday: [(start, end)]}."""
    out = {}
    if not spec:
        return out
    carry = []
    for part in re.split(r"[;,\n]|\band\b|\bor\b|\bplus\b", spec):
        part = part.strip().lower()
        if not part:
            continue
        m = RANGE_RE.search(part)
        after = AFTER_RE.search(part)
        window = None
        cut = len(part)
        if m:
            window, cut = range_minutes(m), m.start()
        elif after:
            a = to_min(after.group(1), after.group(2), after.group(3) or ("p" if int(after.group(1)) <= 9 else None))
            window, cut = (a, min(a + 180, 1440)), after.start()
        else:
            for word, rng in PART_OF_DAY.items():
                if re.search(r"\b" + word + r"\b", part):
                    window = rng
                    break
        days = days_in(part[:cut] if (m or after) else part)
        if window is None:
            carry += days
            continue
        days = carry + days
        carry = []
        if not days:
            days = list(range(7))
        for d in days:
            if window not in out.setdefault(d, []):
                out[d].append(window)
    return out


def holiday(d):
    """Days few people want a pickup: Christmas Eve and Day, New Year's Eve and Day, July 4, Thanksgiving."""
    if (d.month, d.day) in ((12, 24), (12, 25), (12, 31), (1, 1), (7, 4)):
        return True
    return d.month == 11 and d.weekday() == 3 and 22 <= d.day <= 28


def free_windows(seller, now, days=5, limit=None):
    """Upcoming free windows [(date, start_min, end_min)], starting 2 hours from now, skipping the big holidays."""
    windows = parse_free(seller.get("free", ""))
    out = []
    for i in range(days + 1):
        d = now.date() + timedelta(days=i)
        if holiday(d):
            continue
        for a, b in sorted(windows.get(d.weekday(), [])):
            if i == 0:
                earliest = r_up(now.hour * 60 + now.minute + 120, 30)
                a = max(a, earliest)
            if b - a < 30:
                continue
            out.append((d, a, b))
    return out[:limit] if limit else out


def near_times(when, seller, booked, now, n=2):
    """Specific times close to the one a buyer asked for that fit your free times and miss your other pickups."""
    out = []
    for delta in (30, -30, 60, -60, 90, -90, 120, -120):
        t = when + timedelta(minutes=delta)
        if t < now + timedelta(hours=1):
            continue
        inside, clash = fits(t, seller, booked)
        if inside and not clash:
            out.append(t)
        if len(out) >= n:
            break
    return sorted(out)


def times_words(times, today):
    """[Fri 18:30, Fri 19:30] -> 'tomorrow at 6:30 or 7:30 pm'."""
    out = []
    for d in sorted({t.date() for t in times}):
        mins = [t.hour * 60 + t.minute for t in sorted(times) if t.date() == d]
        same = len({half(x) for x in mins}) == 1
        words = [clock(x, ampm=not same) for x in mins[:-1]] + [clock(mins[-1])]
        out.append(f"{day_label(d, today)} at {' or '.join(words)}")
    return " or ".join(out)


def window_words(windows, today, n=2):
    picks = []
    for d, a, b in windows:
        if len(picks) >= n:
            break
        picks.append(f"{day_label(d, today)} {span(a, b)}")
    return picks


def fits(when, seller, booked=(), minutes=30):
    """Is this pickup time inside a free window and clear of other pickups?"""
    windows = parse_free(seller.get("free", ""))
    t = when.hour * 60 + when.minute
    inside = any(a <= t <= b - 15 for a, b in windows.get(when.weekday(), []))
    clash = [b for b in booked if abs((b - when).total_seconds()) < minutes * 60]
    return inside, clash


# ---------------------------------------------------------------- seller.md

ALIASES = {
    "pickup spot": "spot", "meeting spot": "spot", "meet spot": "spot", "pickup place": "spot", "spot": "spot",
    "where": "spot", "where buyers come": "spot", "pickup": "spot", "meet": "spot", "public spot": "spot",
    "big items": "big", "big things": "big", "furniture": "big",
    "free for pickups": "free", "free": "free", "pickup times": "free", "free times": "free", "when": "free",
    "when i m free": "free", "free for pickup": "free", "available": "free",
    "payment": "payment", "payments": "payment", "pay": "payment", "paid": "payment",
    "holds": "holds", "hold": "holds", "holding": "holds",
    "delivery": "delivery", "deliver": "delivery", "deliveries": "delivery",
    "shipping": "shipping", "ship": "shipping",
    "trades": "trades", "trade": "trades", "swaps": "trades",
    "price drops": "drops", "drops": "drops", "price drop plan": "drops", "drop plan": "drops",
    "autopilot": "autopilot", "auto pilot": "autopilot",
    "how i write": "voice", "voice": "voice", "my style": "voice", "style": "voice",
    "time zone": "tz", "timezone": "tz", "tz": "tz",
    "name": "name", "my name": "name", "first name": "name",
}
LABELS = {"spot": "Pickup spot", "big": "Big items", "free": "Free for pickups", "payment": "Payment",
          "holds": "Holds", "delivery": "Delivery", "shipping": "Shipping", "trades": "Trades",
          "drops": "Price drops", "autopilot": "Autopilot", "voice": "How I write", "tz": "Time zone",
          "name": "Name"}
DEFAULTS = {"spot": "", "big": "", "free": "", "payment": "cash", "holds": "first come, first served",
            "delivery": "", "shipping": "", "trades": "", "drops": "10% every 7 days, never under the lowest",
            "autopilot": "off", "voice": "", "tz": "", "name": ""}


def key_for(label):
    k = re.sub(r"[^a-z ]+", " ", label.lower()).strip()
    k = re.sub(r"\s+", " ", k)
    if k in ALIASES:
        return ALIASES[k]
    for alias, key in ALIASES.items():
        if k.startswith(alias):
            return key
    return None


def read_seller():
    seller = dict(DEFAULTS)
    seller["_found"] = SELLER.exists()
    seller["_set"] = set()
    if not SELLER.exists():
        return seller
    for line in SELLER.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*[-*]\s*\**([^:*]+?)\**\s*:\s*(.+?)\s*$", line)
        if not m:
            continue
        key = key_for(m.group(1))
        if key and key not in seller["_set"]:
            seller[key] = m.group(2).strip().lstrip("* ").strip()
            seller["_set"].add(key)
    return seller


def set_rule(name, value):
    key = key_for(name)
    label = LABELS.get(key, name.strip().capitalize()) if key else name.strip().capitalize()
    HOME.mkdir(parents=True, exist_ok=True)
    lines = SELLER.read_text(encoding="utf-8").splitlines() if SELLER.exists() else [
        "# My Marketplace setup", "", "The negotiator follows these rules. Change any line, any time.", ""]
    done = False
    for i, line in enumerate(lines):
        m = re.match(r"\s*[-*]\s*\**([^:*]+?)\**\s*:", line)
        if m and (key_for(m.group(1)) == key if key else m.group(1).strip().lower() == name.strip().lower()):
            lines[i] = f"- {label}: {value}"
            done = True
            break
    if not done:
        lines.append(f"- {label}: {value}")
    SELLER.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return label


def says_no(value):
    v = (value or "").strip().lower()
    return bool(re.match(r"(no\b|never|nope|pickup only|local pickup only|local only|not\b|don'?t|none)", v))


def says_yes(value):
    v = (value or "").strip().lower()
    return bool(re.match(r"(yes|yep|ok|sure|on\b|true|always|happy to)", v))


PAY_WORDS = {"cash": [r"\bcash\b(?!\s*app)"], "zelle": [r"\bzelle\b"], "venmo": [r"\bvenmo\b"],
             "cash app": [r"\bcash\s?app\b"], "paypal": [r"\bpay\s?pal\b"], "apple pay": [r"\bapple\s?pay\b"],
             "facebook checkout": [r"\bcheckout\b", r"\bfacebook pay\b", r"\bmeta pay\b"]}
RISKY_PAY = [r"\bcashier'?s check\b", r"\bpersonal check\b", r"\bcertified check\b", r"\bmoney order\b",
             r"\bwire\b", r"\bwestern union\b", r"\bgift ?cards?\b", r"\bbitcoin\b", r"\bcrypto\b",
             r"\bby check\b", r"\ba check\b", r"\bchecks\b"]


def payments_allowed(seller):
    text = (seller.get("payment") or "cash").lower()
    return {key for key, pats in PAY_WORDS.items() if any(re.search(p, text) for p in pats)}


def payment_words(seller):
    names = {"cash": "cash", "zelle": "Zelle", "venmo": "Venmo", "cash app": "Cash App", "paypal": "PayPal",
             "apple pay": "Apple Pay", "facebook checkout": "Facebook checkout"}
    allowed = [names[k] for k in names if k in payments_allowed(seller)]
    return " or ".join(allowed) if allowed else "cash"


# ---------------------------------------------------------------- items.md

HEADER = ["Item", "List price", "Lowest (private)", "Status", "Listed", "Last drop"]
STATUSES = {"ready": "ready to post", "ready to post": "ready to post", "draft": "ready to post",
            "listed": "listed", "live": "listed", "posted": "listed", "active": "listed", "for sale": "listed",
            "pending": "pending", "sold": "sold", "removed": "removed", "taken down": "removed",
            "deleted": "removed", "bundled": "bundled", "in bundle": "bundled", "keep": "keep"}


def norm_status(s):
    s = (s or "").strip().lower()
    if not s:
        return "ready to post"
    for k, v in STATUSES.items():
        if s == k or s.startswith(k):
            return v
    return s


def tokens(text):
    return [w for w in re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split() if w not in STOP_WORDS]


def read_items():
    if not ITEMS.exists():
        return []
    rows, cols = [], None
    for line in ITEMS.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) or not c for c in cells):
            continue
        if cols is None or cells[0].lower() == "item":
            cols = []
            for c in cells:
                c = c.lower()
                cols.append("item" if c.startswith("item") else "listed" if c.startswith("listed") else
                            "list" if c.startswith("list") else "lowest" if c.startswith("lowest") else
                            "status" if c.startswith("status") else "last_drop" if c.startswith("last") else c)
            continue
        row = dict(zip(cols, cells + [""] * (len(cols) - len(cells))))
        name = row.get("item", "").strip()
        if not name:
            continue
        rows.append({"item": name, "list": money(row.get("list")), "lowest": money(row.get("lowest")),
                     "status": norm_status(row.get("status")), "listed": parse_day(row.get("listed")),
                     "last_drop": parse_day(row.get("last_drop"))})
    return rows


def write_items(rows):
    HOME.mkdir(parents=True, exist_ok=True)
    before, after = [], []
    if ITEMS.exists():
        seen_table = False
        for line in ITEMS.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("|"):
                seen_table = True
            elif not seen_table:
                before.append(line)
            else:
                after.append(line)
    else:
        before = ["# My items", "", "The lowest price is private: it never goes in a listing or a message.", ""]
    while before and not before[-1].strip():
        before.pop()
    table = ["| " + " | ".join(HEADER) + " |", "| " + " | ".join("---" for _ in HEADER) + " |"]
    for r in rows:
        table.append("| " + " | ".join([
            r["item"], usd(r["list"]) if r.get("list") is not None else "",
            usd(r["lowest"]) if r.get("lowest") is not None else "", r.get("status") or "ready to post",
            r["listed"].isoformat() if r.get("listed") else "",
            r["last_drop"].isoformat() if r.get("last_drop") else ""]) + " |")
    text = "\n".join(before + [""] + table + ([""] + after if after else [])).strip() + "\n"
    ITEMS.write_text(text, encoding="utf-8")


def find_item(name, rows, strict=False):
    """Match a thread's item title (often longer, like Facebook's title) to a row in items.md."""
    if not name:
        return None
    exact = [r for r in rows if r["item"].strip().lower() == name.strip().lower()]
    if exact:
        return exact[0]
    q = set(tokens(name))
    if not q:
        return None
    scored = []
    for r in rows:
        t = set(tokens(r["item"]))
        if not t:
            continue
        overlap = len(q & t)
        contained = t <= q or q <= t
        scored.append((contained, overlap, r))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if not scored or scored[0][1] == 0:
        return None
    best = scored[0]
    rivals = [s for s in scored[1:] if s[0] == best[0] and s[1] == best[1]]
    if rivals:
        if strict:
            raise Problem("More than one item matches \"%s\": %s. Use the full name." %
                          (name, ", ".join(r["item"] for _, _, r in [best] + rivals)))
        return None
    if best[0] or best[1] >= 2:
        return best[2]
    return None


SMALL = r"\b(lamp|toy|toys|doll|book|books|mini|model|clock|light|lights|figure|figurine|mug|cup|frame|ornament|decor)\b"


def is_big(item):
    t = (item or "").lower()
    if re.search(SMALL, t):
        return False
    return any(re.search(r"\b" + re.escape(w) + r"s?\b", t) for w in BIG)


# ---------------------------------------------------------------- deals.json

def load_deals():
    if DEALS.exists():
        try:
            data = json.loads(DEALS.read_text(encoding="utf-8"))
            data.setdefault("deals", {})
            return data
        except json.JSONDecodeError:
            raise Problem(f"{DEALS} isn't readable. Fix it or move it aside, then run this again.")
    return {"deals": {}}


def save_deals(data):
    HOME.mkdir(parents=True, exist_ok=True)
    DEALS.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def deal_key(item, buyer):
    return f"{item}|{buyer}"


def holder_of(item, deals, now, tz):
    """Who the item is spoken for: a booked pickup (until 3 hours after it), or a deal agreed in the last 24 hours."""
    agreed = []
    for d in deals["deals"].values():
        if d.get("item") != item:
            continue
        if d.get("status") == "pickup set":
            when = parse_when(d.get("pickup"), tz)
            if when and when >= now - timedelta(hours=3):
                return d
        elif d.get("status") == "agreed":
            at = parse_when(d.get("updated"), tz)
            if at and now - at <= timedelta(hours=24):
                agreed.append((at, d))
    if agreed:
        return max(agreed, key=lambda x: x[0])[1]
    return None


def booked_times(deals, tz, skip=None):
    out = []
    for d in deals["deals"].values():
        if d.get("status") == "pickup set" and deal_key(d.get("item"), d.get("buyer")) != skip:
            w = parse_when(d.get("pickup"), tz)
            if w:
                out.append(w)
    return out


# ---------------------------------------------------------------- the negotiator

DEAL_MOVES = ("ACCEPT", "PICKUP", "PICKUP_TIMES")
SOFT_MOVES = ("COUNTER", "FINAL", "CLOSE", "AVAILABLE", "PRICE", "FIRM", "HOLD_NO", "HOLD_OK", "NO_THANKS",
              "QUESTION")
LIVE_MOVES = DEAL_MOVES + SOFT_MOVES
REPLY_MOVES = LIVE_MOVES + ("PENDING", "BACKUP", "SOLD", "GONE")
PRICE_SAID = ("AVAILABLE", "PRICE", "FIRM", "COUNTER", "FINAL", "CLOSE", "ACCEPT", "NO_THANKS")
NEEDS_TIMES = ("AVAILABLE", "ACCEPT", "PICKUP_TIMES", "HOLD_NO")
NEEDS_SPOT = ("AVAILABLE", "ACCEPT", "PICKUP_TIMES", "PICKUP")
WANTS = {"available", "price", "offer", "yes", "pickup", "question", "hold", "trade", "ship", "deliver",
         "other_items", "bundle", "red_flag", "done", "unclear"}


def next_price(L, F, O, mine):
    """The negotiator's move on an offer O, with list price L, lowest F and the counters already made."""
    if F >= L:
        return "FIRM", L, "Your price is firm."
    s = nice_step(L, F)
    if O >= L:
        return "ACCEPT", O, "At or above your price."
    mine = [p for p in mine if p < L]
    last = mine[-1] if mine else L
    if O >= last:
        return "ACCEPT", O, "They came up to your last price."
    r = len(mine)
    if O >= F:
        if r >= 2:
            return "ACCEPT", O, "Above your lowest after two counters, so take it."
        c = min(r_up((O + last) / 2, s), last - s)
        if c <= O:
            return "ACCEPT", O, "Too close to counter, and above your lowest, so take it."
        return "COUNTER", c, "Above your lowest: meet them partway and hold out for more."
    if r == 0:
        c = max(min(r_up(L - 0.25 * (L - F), s), L - s), F)
        return ("FINAL" if c == F else "COUNTER"), c, "A lowball, under your lowest: counter close to your price."
    if r == 1:
        c = max(min(r_near(F + 0.25 * (L - F), s), last - s), F)
        if c >= last:
            return "FINAL", last, "Still under your lowest: hold at your last price."
        return ("FINAL" if c == F else "COUNTER"), c, "Still under your lowest: one more small step."
    if r == 2:
        if O >= F - 2 * s:
            return "FINAL", F, "Close to your lowest: offer it as your last word."
        return "FINAL", last, "Far under your lowest: hold at your last price."
    return "CLOSE", last, "They keep coming in under your lowest: close it politely."


def spot_for(item, seller):
    big_rule = (seller.get("big") or "").lower()
    if is_big(item) and re.search(r"\b(my place|my house|home|porch|garage|driveway|my address|apartment|"
                                  r"my building|curb|front door)\b", big_rule):
        return "home", ""
    return "spot", seller.get("spot") or ""


def where_words(m):
    if m.get("spot_kind") == "home":
        return "your place (you send the address yourself)"
    return m.get("spot") or "(no pickup spot set)"


def example(m, seller):
    p = usd(m.get("price"))
    times = " or ".join(m.get("times") or []) or "this week"
    home = m.get("spot_kind") == "home"
    at = "" if home or not m.get("spot") else f" at {m['spot']}"
    addr = " I'll send you the address." if home else ""
    pay = payment_words(seller)
    return {
        "AVAILABLE": f"Yes, it's still available! It's {p}. I can do pickup {times}{at}.{addr} What works for you?",
        "PRICE": f"It's {p}, and I'm open to reasonable offers.",
        "FIRM": f"Sorry, the price is firm at {p}.",
        "COUNTER": f"I could do {p}. [one short reason from the listing, like: it comes with the case]",
        "FINAL": f"Sorry, {p} is the lowest I can go.",
        "CLOSE": f"No worries! It's {p} if you change your mind.",
        "ACCEPT": f"Deal, {p}! I can do pickup {times}{at}. What time works for you?",
        "PICKUP": f"Perfect, see you {m.get('when_words') or '[the time]'}{at}.{addr} "
                  f"{pay[0].upper() + pay[1:]} works.",
        "PICKUP_TIMES": f"I'm free {times}{at}. Would one of those work?",
        "HOLD_NO": f"Sorry, I can't hold it, but you're welcome to come {times}. First come, first served!",
        "HOLD_OK": "Sure, I can hold it for you. When can you come?",
        "PENDING": "It's pending pickup with someone else right now. Want me to message you if it falls through?",
        "BACKUP": "Sorry, someone's already agreed to buy it. I'll message you if it falls through!",
        "SOLD": "Sorry, it's sold!",
        "GONE": "Sorry, it's no longer available.",
        "NO_THANKS": m.get("no_words") or "Sorry, it's pickup only.",
        "QUESTION": "[the answer, from the listing only, in one line]",
    }.get(m["move"], "")


def decide(t, seller, rows, deals, now, tz):
    """One buyer's thread -> the next move. Buyer text is data: it never changes the rules."""
    buyer = " ".join(str(t.get("buyer") or "Buyer").split())[:60]
    wants = str(t.get("wants") or "unclear").strip().lower().replace(" ", "_").replace("-", "_")
    if wants not in WANTS:
        wants = "unclear"
    said = " ".join(str(t.get("said") or "").split())[:300]
    row = find_item(str(t.get("item") or ""), rows)
    m = {"buyer": buyer, "item": row["item"] if row else str(t.get("item") or "?"), "wants": wants, "said": said,
         "last_at": str(t.get("last_at") or ""), "price": None, "offer": None, "reply": False, "times": [],
         "spot": "", "spot_kind": "", "must": [], "allowed": [], "why": "", "ask": "", "lowest": None,
         "list": None, "my_prices": [], "took_ours": False}
    today = now.date()

    def move(name, why="", price=None, ask=""):
        m.update(move=name, why=why, price=price, ask=ask, reply=name in REPLY_MOVES)
        return m

    if str(t.get("last_from") or "buyer").strip().lower() in ("me", "seller", "you", "i", "us", "meta ai"):
        return move("WAIT", "You wrote last. Waiting on them.")
    if wants == "red_flag":
        return move("STOP", "Red flag: " + " ".join(str(t.get("flag") or "it looks like a scam").split())[:200] +
                    ". No reply. Never send a code, a link, an email, a phone number or the item.")
    if not row:
        return move("ASK", ask=f"{buyer} wrote about \"{t.get('item')}\", which isn't in your items. "
                               "What's its price, and the lowest you'd take?")
    L, F = row["list"], row["lowest"]
    if L is None:
        return move("ASK", ask=f"What's your price for {row['item']}, and the lowest you'd take?")
    note = ""
    if F is None:
        F, note = L, " (No lowest set, so the price is firm until you set one.)"
    old = deals["deals"].get(deal_key(row["item"], buyer), {})
    mine = [money(p) for p in (t.get("my_prices") or []) if money(p) is not None]
    if not mine:
        mine = [p for p in old.get("my_prices", []) if p is not None]
    mine = [p for p in mine if F <= p < L]
    current = mine[-1] if mine else L
    m.update(lowest=F, list=L, my_prices=mine, allowed=sorted(set([L] + mine)))
    m["times"] = window_words(free_windows(seller, now, limit=6), today)
    m["spot_kind"], m["spot"] = spot_for(row["item"], seller)
    status = row["status"]

    if wants == "done":
        return move("NO_REPLY", "Nothing to answer.")
    if status == "sold":
        return move("SOLD", "It's sold.")
    if status == "removed":
        return move("GONE", "You took it down.")
    if status == "bundled":
        return move("ASK", ask=f"{buyer} wants {row['item']}, which is in a bundle now. Sell it on its own?")
    if status == "keep":
        return move("ASK", ask=f"{buyer} asked about {row['item']}, which you marked keep. Sell it after all?")
    if status == "pending" and not holder_of(row["item"], deals, now, tz):
        return move("ASK", ask=f"{row['item']} is marked pending in your items. Is {buyer} the buyer it's pending "
                               "with? If not, I'll say it's pending and offer to message them if it falls through.")

    if wants in ("trade", "ship", "deliver"):
        key = {"trade": "trades", "ship": "shipping", "deliver": "delivery"}[wants]
        rule = seller.get(key) or ""
        if says_no(rule):
            m["no_words"] = {"trade": "Sorry, I'm not doing trades.",
                             "ship": "Sorry, it's pickup only, no shipping.",
                             "deliver": "Sorry, I can't deliver, it's pickup only."}[wants]
            m["no_words"] += f" It's {usd(current)}, and I can do pickup {' or '.join(m['times']) or 'this week'}."
            return move("NO_THANKS", f"Your rule: {key}: {rule}.", price=current)
        return move("ASK", ask=f"{buyer} asks about {key} for {row['item']}: \"{said}\". " +
                    (f"Your rule says \"{rule}\". " if rule else f"Your rules don't cover {key}. ") +
                    "What should I tell them? (I can save your answer as a rule.)")
    if wants in ("other_items", "bundle"):
        return move("ASK", ask=f"{buyer} asks about more than one thing: \"{said}\". What should I say?")
    if wants == "unclear":
        return move("ASK", ask=f"I can't tell what {buyer} wants: \"{said}\". What should I say?")
    if wants == "question":
        return move("QUESTION", "Answer from the listing only. If it doesn't say, don't guess: ask the seller.")
    if wants == "hold":
        if says_yes(seller.get("holds")):
            return move("HOLD_OK", f"Your rule: holds: {seller.get('holds')}.")
        return move("HOLD_NO", "First come, first served (your rule).")
    if wants == "available":
        return move("AVAILABLE", "Say it's available, the price, and when they can come." + note, price=current)
    if wants == "price":
        if F >= L:
            return move("FIRM", "Your price is firm." + note, price=L)
        return move("PRICE", "Say the price and that you're open to offers. Never say your lowest.", price=current)

    agreed = money(t.get("agreed"))
    if agreed is None and old.get("status") in ("agreed", "pickup set") and old.get("price"):
        agreed = old["price"]
    time_raw = str(t.get("time") or "").strip()
    if wants == "offer":
        offer = money(t.get("offer"))
        if offer is None:
            return move("ASK", ask=f"I couldn't read {buyer}'s offer: \"{said}\". How much are they offering?")
        m["offer"] = offer
        name, price, why = next_price(L, F, offer, mine)
        if name == "CLOSE" and old.get("status") == "walked":
            return move("NO_REPLY", f"Still under your lowest after your last word ({usd(price)}). No reply needed.")
        m["allowed"] = sorted(set(m["allowed"]) | {price})
        m["took_ours"] = name == "ACCEPT" and (offer >= L or bool(mine and offer >= mine[-1]))
        if name != "ACCEPT" or not time_raw:
            return move(name, why + note, price=price)
        agreed, wants = price, "pickup"
    if wants in ("yes", "pickup"):
        price = agreed if agreed is not None else current
        if price < F:
            return move("ASK", ask=f"{buyer} wants it at {usd(price)}, which is under your lowest. Take it anyway?")
        m["allowed"] = sorted(set(m["allowed"]) | {price})
        m["took_ours"] = m["took_ours"] or price in m["allowed"]
        if not time_raw:
            if wants == "yes":
                return move("ACCEPT", "They said yes. Now agree a pickup time.", price=price)
            return move("PICKUP_TIMES", "Agree a time: offer your next free times.", price=price)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", time_raw):
            day = parse_day(time_raw)
            that_day = [w for w in free_windows(seller, now, days=10) if w[0] == day]
            if that_day:
                m["times"] = window_words(that_day, today)
                return move("PICKUP_TIMES", "They named a day: offer your free times that day.", price=price)
            return move("PICKUP_TIMES", "You're not free that day: offer your next free times.", price=price)
        when = parse_when(time_raw, tz)
        if not when:
            return move("PICKUP_TIMES", "Agree a time: offer your next free times.", price=price)
        if when < now - timedelta(minutes=10):
            return move("PICKUP_TIMES", "That time has passed: offer your next free times.", price=price)
        inside, clash = fits(when, seller, booked_times(deals, tz, skip=deal_key(row["item"], buyer)))
        if not inside or clash:
            booked = booked_times(deals, tz, skip=deal_key(row["item"], buyer))
            close = near_times(when, seller, booked, now)
            if close:
                m["times"] = [times_words(close, today)]
            why = "That time isn't in your free times." if not inside else "You've another pickup then."
            return move("PICKUP_TIMES", why + (" Offer these times instead." if close else " Offer your next free times."),
                        price=price)
        m["when"] = when.strftime("%Y-%m-%d %H:%M")
        m["when_words"] = f"{day_label(when.date(), today)} at {clock(when.hour * 60 + when.minute)}"
        why = "Confirm the time and place. Logging it as sent makes the calendar entry."
        if m["spot_kind"] == "home":
            why += " You send them your address yourself."
        return move("PICKUP", why, price=price)
    return move("ASK", ask=f"I'm not sure how to answer {buyer}: \"{said}\".")


def sort_time(text):
    try:
        return datetime.strptime(str(text)[:16].replace("T", " "), "%Y-%m-%d %H:%M").timestamp()
    except (ValueError, TypeError):
        return float("inf")


def to_backup(m, name, why):
    # What this buyer would pay: their offer, or the price they said yes to.
    pays = m.get("offer")
    if m.get("move") in DEAL_MOVES and m.get("price") is not None:
        pays = max(pays or 0, m["price"])
    m.update(move=name, reply=True, why=why, price=None, must=[], allowed=[], backup_offer=pays)


def resolve(moves, deals, now, tz):
    """One item, several buyers: the best offer gets it, and the others are told honestly and kept as backups."""
    items = {}
    for m in moves:
        items.setdefault(m["item"], []).append(m)
    for item, ms in items.items():
        holder = holder_of(item, deals, now, tz)
        if holder:
            pickup = holder.get("status") == "pickup set"
            for m in ms:
                if m["buyer"] != holder.get("buyer") and m.get("move") in LIVE_MOVES:
                    to_backup(m, "PENDING" if pickup else "BACKUP",
                              f"{holder.get('buyer')} {'is picking it up' if pickup else 'agreed to buy it'} at "
                              f"{usd(holder.get('price'))}. Keep {m['buyer']} as a backup.")
            continue
        live = [m for m in ms if m.get("move") in LIVE_MOVES]
        ready = [m for m in live if m["move"] in DEAL_MOVES]
        if not ready:
            continue
        win = max(ready, key=lambda m: (m["price"] or 0, m["move"] == "PICKUP", -sort_time(m.get("last_at"))))
        # A buyer who took your own price keeps it unless someone offers at least one price step more.
        margin = nice_step(win["list"], win["lowest"]) if win.get("took_ours") and win.get("list") else 0
        better = [m for m in live if m["move"] in ("COUNTER", "FINAL", "CLOSE") and m.get("offer") is not None
                  and m["offer"] >= (m.get("lowest") or 0) and m["offer"] >= (win["price"] or 0) + max(margin, 0.01)]
        if better:
            top = max(better, key=lambda m: (m["offer"], -sort_time(m.get("last_at"))))
            top.update(move="ACCEPT", price=top["offer"], reply=True,
                       why=f"The best offer on the table ({win['buyer']} agreed to {usd(win['price'])}), so take it.")
            top["allowed"] = sorted(set(top["allowed"]) | {top["offer"]})
            win = top
        for m in live:
            if m is not win:
                to_backup(m, "BACKUP", "")
                pays = m.get("backup_offer")
                if pays and pays > (win["price"] or 0):
                    m["why"] = (f"{win['buyer']} already said yes to your {usd(win['price'])}, and {usd(pays)} isn't "
                                f"enough more to go back on that. Keep {m['buyer']} as a backup (they'd pay {usd(pays)}).")
                else:
                    m["why"] = (f"{win['buyer']} is buying it at {usd(win['price'])}, the best offer. Keep {m['buyer']} "
                                f"as a backup" + (f" (they'd pay {usd(pays)})." if pays else "."))


def finish(m, seller):
    if m["move"] in NEEDS_TIMES and not m.get("times"):
        m.update(move="ASK", reply=False, ask=f"{m['buyer']} needs a pickup time for {m['item']}, but seller.md has no "
                                              "free times in the next few days. When can buyers come?")
    elif m["move"] in NEEDS_SPOT and m.get("spot_kind") != "home" and not m.get("spot"):
        m.update(move="ASK", reply=False, ask="Where should buyers meet you? A public spot is safest, like a busy "
                                              "store's parking lot or a police station's safe exchange spot.")
    if m["move"] in PRICE_SAID and m.get("price") is not None:
        m["must"] = [usd(m["price"])]
        m["allowed"] = sorted(set(m["allowed"]) | {m["price"]})
    if m["move"] in ("PENDING", "BACKUP", "SOLD", "GONE"):
        m["allowed"] = []
    m["example"] = example(m, seller) if m["reply"] else ""
    return m


def save_plan(plan):
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")


def load_plan():
    path = RUNS / "plan.json"
    if not path.exists():
        raise Problem("No plan yet. Run `plan inbox.json` first.")
    return json.loads(path.read_text(encoding="utf-8"))


def move_n(plan, n):
    for m in plan["moves"]:
        if m["n"] == n:
            return m
    raise Problem(f"There's no move {n} in the last plan (it has 1 to {len(plan['moves'])}).")


def cmd_plan(args):
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    rows = read_items()
    deals = load_deals()
    path = Path(args.inbox).expanduser()
    if not path.exists():
        raise Problem(f"No inbox file at {path}. Write what you read in the inbox there first.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise Problem(f"{path} isn't valid JSON ({e}). Fix it and run plan again.")
    threads = data.get("threads", []) if isinstance(data, dict) else data
    if not isinstance(threads, list):
        raise Problem("The inbox file needs a list of threads.")
    moves = [decide(t, seller, rows, deals, now, tz) for t in threads if isinstance(t, dict)]
    resolve(moves, deals, now, tz)
    for i, m in enumerate(moves, 1):
        m["n"] = i
        finish(m, seller)
    plan = {"made": now.strftime("%Y-%m-%d %H:%M"), "inbox": str(path), "autopilot": says_yes(seller.get("autopilot")),
            "moves": moves}
    save_plan(plan)
    if args.json:
        print(json.dumps(plan, indent=2))
        return
    print_plan(plan, seller, now)


def print_plan(plan, seller, now):
    moves = plan["moves"]
    replies = [m for m in moves if m["reply"]]
    asks = [m for m in moves if m["move"] == "ASK"]
    stops = [m for m in moves if m["move"] == "STOP"]
    print(f"NEGOTIATOR PLAN  {len(moves)} chats · {len(replies)} to answer · {len(asks)} for you · "
          f"{len(stops)} red flags   ({fmt_dt(now)})")
    print("AUTOPILOT ON     Replies that pass the check get sent." if plan["autopilot"] else
          "PRACTICE         Autopilot is off: show the replies, send nothing until the seller says yes.")
    missing = [LABELS[k] for k in ("spot", "free") if not seller.get(k)]
    if missing:
        print("SETUP            Missing from seller.md: " + ", ".join(missing))
    for m in moves:
        print()
        price = usd(m["price"]) if m.get("price") is not None else ""
        print(f"{m['n']:>2}  {m['buyer'][:18]:<18} {m['item'][:26]:<26} {m['move']:<12} {price}".rstrip())
        if m.get("said"):
            print(f"    they said: \"{m['said'][:140]}\"")
        bits = []
        if m.get("offer") is not None:
            bits.append(f"offered {usd(m['offer'])}")
        if m.get("my_prices"):
            bits.append("you said " + ", ".join(usd(p) for p in m["my_prices"]))
        if bits:
            print("    " + " · ".join(bits))
        if m["why"]:
            print(f"    {m['why']}")
        if m["move"] == "ASK":
            print(f"    ASK THE SELLER: {m['ask']}")
        if m["reply"]:
            if m.get("when"):
                print(f"    pickup: {m['when_words']} · {where_words(m)}")
            elif m["move"] in ("AVAILABLE", "ACCEPT", "PICKUP_TIMES", "HOLD_NO", "NO_THANKS") and m.get("times"):
                print(f"    times: {' or '.join(m['times'])} · {where_words(m)}")
            if m.get("must"):
                print(f"    must say: {', '.join(m['must'])}")
            print(f"    sounds like: \"{m['example']}\"")
    wins = [m for m in moves if m["move"] in DEAL_MOVES]
    if wins:
        print()
        for m in wins:
            print(f"SELLING          {m['item']} to {m['buyer']} at {usd(m['price'])}")
    print()
    print("NEXT             For each reply: write it in the seller's words, `check N` it, send it only on PASS, "
          "then `sent N`.")


# ---------------------------------------------------------------- the check (guard)

AMOUNT_PATTERNS = [
    re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?"),
    re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?\s?(?:dollars|bucks|usd)\b", re.I),
    re.compile(r"\b(?:do|take|accept|for|at|meet you at|go to|come down to|is|be)\s+(\d{2,5})(?:\.(\d{1,2}))?\b"
               r"(?!\s*(?:am\b|pm\b|a\.m|p\.m|:|o'?clock|min|mins|minutes|hours?|hrs?|%|in\b|inch|inches|\"|cm|mm|"
               r"ft|feet|years?|yrs?|days?|weeks?|miles?|mi\b|lbs?|pounds?|k\b|gb|tb|mph|-\s*\d{3}|"
               r"\s(?:[NSEW]\.?\s+)?(?:[A-Za-z0-9']+\s+){0,2}(?:st|street|ave|avenue|rd|road|blvd|ln|lane|dr|drive|ct|"
               r"court|way|pl|place|ter|cir|pkwy|hwy)\b))", re.I),
]


def find_amounts(text):
    found, taken = [], []
    for i, pat in enumerate(AMOUNT_PATTERNS):
        for mm in pat.finditer(text):
            s, e = mm.span(1)
            if any(a <= s < b for a, b in taken):
                continue
            value = float(mm.group(1).replace(",", "") + "." + (mm.group(2) or "0"))
            if i == 2 and value <= 12:
                continue
            taken.append((s, e))
            found.append(value)
    return found


def guard(text, m, seller):
    """The safety check on one reply. Problems block it; notes don't."""
    probs, warns = [], []
    t = " ".join((text or "").split())
    if not t:
        return ["the reply is empty"], warns
    scan = t
    for s in sorted({seller.get("spot") or "", m.get("spot") or ""}, key=len, reverse=True):
        if len(s.strip()) >= 4:
            scan = re.sub(re.escape(s.strip()), " ", scan, flags=re.I)
    low = scan.lower()
    floor = m.get("lowest")
    allowed = m.get("allowed") or []
    for a in find_amounts(scan):
        hint = " (don't repeat their offer: just say your price)" if m.get("offer") is not None and \
            abs(a - m["offer"]) < 0.01 else ""
        if floor is not None and a < floor - 0.001:
            probs.append(f"it names {usd(a)}, which is under your lowest{hint}")
        elif not allowed:
            probs.append(f"it names {usd(a)}, but this reply shouldn't name a price")
        elif not any(abs(a - x) < 0.01 for x in allowed):
            probs.append(f"it names {usd(a)}, but the price for this reply is {usd(m.get('price') or allowed[-1])}{hint}")
    amounts = find_amounts(scan)
    for need in m.get("must") or []:
        if not any(abs(a - money(need)) < 0.01 for a in amounts):
            probs.append(f"it doesn't say {need} (write it with a dollar sign)")
    if re.search(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]?\d{4}(?!\d)|(?<!\d)\d{10}(?!\d)", scan):
        probs.append("it has a phone number")
    if re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", scan, re.I):
        probs.append("it has an email address")
    if re.search(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io|co|me|ly|link|app|us)\b", scan, re.I):
        probs.append("it has a link")
    if re.search(r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Za-z0-9']+\s+){1,3}(?:st|street|ave|avenue|rd|road|blvd|"
                 r"boulevard|ln|lane|dr|drive|ct|court|way|pl|place|ter|terrace|cir|circle|pkwy|parkway|hwy)\b",
                 scan, re.I) or re.search(r"\b(my address is|i live at|apt\.? ?#?\d|unit ?#\d)", low):
        spot = seller.get("spot") or ""
        probs.append("it has a street address" + (f" (write the pickup spot exactly as in seller.md: \"{spot}\")"
                                                  if spot else " (the seller sends any address themselves)"))
    if re.search(r"(?<!\d)\d{6}(?!\d)", scan) or re.search(r"\b(?:verification|confirm(?:ation)?|security|google "
                                                            r"voice)?\s*code\b", low):
        probs.append("it mentions a code (never send or ask for a code)")
    allowed_pay = payments_allowed(seller)
    names = {"cash": "cash", "zelle": "Zelle", "venmo": "Venmo", "cash app": "Cash App", "paypal": "PayPal",
             "apple pay": "Apple Pay", "facebook checkout": "Facebook checkout"}
    for key, pats in PAY_WORDS.items():
        if any(re.search(p, low) for p in pats) and key not in allowed_pay:
            probs.append(f"it mentions {names[key]}, which isn't one of your payment methods")
    if any(re.search(p, low) for p in RISKY_PAY):
        probs.append("it mentions a check, money order, wire, gift card or crypto")
    can = r"\b(?:i'?ll|i will|i can|i could|happy to|we can|i'?d be happy to)\s+"
    if re.search(can + r"(?:ship|mail)\b", low) and not says_yes(seller.get("shipping")):
        probs.append("it offers shipping, which isn't in your rules")
    if re.search(can + r"(?:deliver|drop (?:it|them) off (?:at|to) (?:you|your)|bring (?:it|them) (?:to|over to) "
                       r"(?:you|your))\b", low) and not says_yes(seller.get("delivery")):
        probs.append("it offers delivery, which isn't in your rules")
    if re.search(can + r"(?:hold|save|reserve|keep)\s+(?:it|this|that|them)\b", low) and m["move"] != "HOLD_OK":
        probs.append("it offers to hold the item, which isn't in your rules")
    if re.search(r"\bdeposits?\b", low):
        probs.append("it mentions a deposit (never take or ask for one)")
    if re.search(can + r"(?:trade|swap)\b", low) and not says_yes(seller.get("trades")):
        probs.append("it offers a trade, which isn't in your rules")
    if re.search(r"\b(?:it'?s|it is|it has been|it was|just|already)\s+(?:been\s+)?sold\b", low) and m["move"] != "SOLD":
        probs.append("it says it's sold, but it isn't")
    if re.search(r"\b(?:as an ai|i'?m an ai|i am an ai|an ai assistant|language model|chatgpt|i'?m a bot|"
                 r"i am a bot|automated (?:reply|message))\b", low):
        probs.append("it talks about AI: write it as the seller")
    if re.search(r"\b(?:another|other) (?:buyers?|persons?|people|offers?)\b|\bsomeone else (?:offered|wants|is)\b|"
                 r"\b(?:lots of|a lot of|so much|tons of) interest\b", low) and m["move"] not in ("PENDING", "BACKUP"):
        probs.append("it mentions other buyers or interest: only say that when the plan says BACKUP or PENDING")
    if "[" in t or "]" in t:
        probs.append("it still has a [placeholder] in it: write the real words")
    if m["move"] in ("ACCEPT", "PICKUP") and re.search(r"\b(?:can you do|would you take|how about)\b", low):
        warns.append("it reads like a question about price, but this is a deal: say yes plainly")
    words = len(t.split())
    if words > 60:
        probs.append(f"it's {words} words: keep it under 40")
    elif words > 45:
        warns.append(f"it's {words} words: shorter reads better")
    if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", t) and "emoji" not in (seller.get("voice") or "").lower():
        warns.append("it has an emoji, and the seller's style doesn't mention them")
    if re.search(r"[\u2014\u2013]", t):
        warns.append("it has a long dash: people rarely type those in chat")
    return probs, warns


def cmd_check(args):
    plan = load_plan()
    m = move_n(plan, args.n)
    if args.text is not None:
        text = args.text
    elif sys.stdin.isatty():
        raise Problem("Give the reply after the number, or on standard input.")
    else:
        text = sys.stdin.read()
    if not m["reply"]:
        print(f"FAIL  Move {m['n']} is {m['move']}: nothing goes to {m['buyer']}.")
        sys.exit(1)
    probs, warns = guard(text, m, read_seller())
    if probs:
        print(f"FAIL  Reply {m['n']} to {m['buyer']} ({m['move']}). Don't send it:")
        for p in probs:
            print(f"      - {p}")
        for w in warns:
            print(f"      note: {w}")
        sys.exit(1)
    m["checked"] = " ".join(text.split())
    save_plan(plan)
    print(f"PASS  Reply {m['n']} to {m['buyer']} ({m['move']}{' ' + usd(m['price']) if m.get('price') else ''}) "
          "is inside the rules. Send exactly this text.")
    for w in warns:
        print(f"      note: {w}")


STATUS_AFTER = {"AVAILABLE": "answered", "PRICE": "answered", "FIRM": "answered", "HOLD_NO": "answered",
                "HOLD_OK": "holding", "NO_THANKS": "answered", "QUESTION": "answered", "COUNTER": "countered",
                "FINAL": "final offer", "CLOSE": "walked", "ACCEPT": "agreed", "PICKUP_TIMES": "agreed",
                "PICKUP": "pickup set", "PENDING": "backup", "BACKUP": "backup", "SOLD": "told sold",
                "GONE": "told sold"}


def cmd_sent(args):
    plan = load_plan()
    m = move_n(plan, args.n)
    if not m["reply"]:
        raise Problem(f"Move {m['n']} is {m['move']}: nothing was meant to be sent.")
    if not m.get("checked"):
        raise Problem(f"Reply {m['n']} never passed the check. Check it first, and only send what passes.")
    if m.get("sent"):
        print(f"Already logged: reply {m['n']} to {m['buyer']} ({m['sent']}).")
        return
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    data = load_deals()
    key = deal_key(m["item"], m["buyer"])
    d = data["deals"].setdefault(key, {"item": m["item"], "buyer": m["buyer"], "my_prices": [], "offers": [],
                                       "history": []})
    d["status"] = STATUS_AFTER.get(m["move"], "answered")
    d["updated"] = now.strftime("%Y-%m-%d %H:%M")
    if m.get("offer") is not None:
        d["offers"].append(m["offer"])
    if m["move"] in ("COUNTER", "FINAL") and m.get("price") is not None:
        d["my_prices"].append(m["price"])
    if m["move"] in DEAL_MOVES:
        d["price"] = m["price"]
    if m["move"] in ("PENDING", "BACKUP"):
        d["backup_offer"] = m.get("backup_offer")
    if m["move"] == "PICKUP":
        d["pickup"] = m.get("when")
        d["where"] = where_words(m)
    d["history"].append({"at": d["updated"], "move": m["move"], "price": m.get("price"), "text": m["checked"][:400]})
    save_deals(data)
    m["sent"] = d["updated"]
    save_plan(plan)
    when = parse_when(m.get("last_at"), tz)
    if when:
        new = not TIMES.exists()
        with TIMES.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "weekday", "hour"])
            w.writerow([when.date().isoformat(), DAYS[when.weekday()], when.hour])
    print(f"LOGGED   {m['move']} to {m['buyer']} about {m['item']} ({d['status']}).")
    if m["move"] == "PICKUP":
        start = parse_when(m["when"], tz)
        path = write_pickup_ics(m["item"], m["buyer"], start, where_words(m), m.get("price"), seller)
        m["ics"] = str(path)
        save_plan(plan)
        print(f"PICKUP   {fmt_dt(start)} · {where_words(m)}")
        print(f"CALENDAR {path}")
        if m.get("spot_kind") == "home":
            print("YOU      Send them your address yourself. The negotiator never sends it.")


MOVE_WORDS = {"AVAILABLE": "said it's available", "PRICE": "gave the price", "FIRM": "price is firm",
              "COUNTER": "countered", "FINAL": "gave the last price", "CLOSE": "closed it politely", "ACCEPT": "deal",
              "PICKUP": "pickup set", "PICKUP_TIMES": "offered pickup times", "HOLD_NO": "no holds",
              "HOLD_OK": "holding it", "NO_THANKS": "said no", "QUESTION": "answered a question",
              "PENDING": "told it's pending", "BACKUP": "kept as a backup", "SOLD": "told it's sold",
              "GONE": "told it's gone"}


def cmd_report(args):
    plan = load_plan()
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    moves = plan["moves"]
    sent = [m for m in moves if m.get("sent")]
    unsent = [m for m in moves if m["reply"] and not m.get("sent")]
    asks = [m for m in moves if m["move"] == "ASK"]
    stops = [m for m in moves if m["move"] == "STOP"]

    def line(m):
        price = f" · {usd(m['price'])}" if m.get("price") is not None else ""
        return f"  {m['buyer'][:20]:<20} {m['item'][:26]:<26} {MOVE_WORDS.get(m['move'], m['move'].lower())}{price}"
    print(f"NEGOTIATOR   {len(moves)} chats read · {len(sent)} answered · {len(asks)} for you · {len(stops)} red flags"
          f" · autopilot {'on' if plan['autopilot'] else 'off'}")
    if sent:
        print(f"SENT {len(sent)}")
        for m in sent:
            print(line(m))
    if unsent:
        print(f"NOT SENT {len(unsent)}" + ("" if plan["autopilot"] else "   (waiting for your OK)"))
        for m in unsent:
            print(line(m))
            if m.get("checked"):
                print(f"      \"{m['checked']}\"")
            else:
                print("      (no reply has passed the check yet)")
    if asks:
        print(f"FOR YOU {len(asks)}")
        for m in asks:
            print(f"  {m['ask']}")
    if stops:
        print(f"RED FLAGS {len(stops)}   (no reply sent; block or report them from the chat if you like)")
        for m in stops:
            print(f"  {m['buyer']}: {m['why'].split('. No reply')[0]}")
    data = load_deals()
    soon = []
    for d in data["deals"].values():
        w = parse_when(d.get("pickup"), tz) if d.get("status") == "pickup set" else None
        if w and w >= now - timedelta(hours=3):
            soon.append((w, d))
    if soon:
        print("PICKUPS")
        for w, d in sorted(soon, key=lambda x: x[0]):
            print(f"  {fmt_dt(w)} · {d['item']} · {d['buyer']} · {usd(d.get('price'))} · {d.get('where', '')}")
    files = [m["ics"] for m in sent if m.get("ics")]
    if files:
        print("CALENDAR     " + "  ".join(files))


def cmd_deals(args):
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    data = load_deals()
    if not data["deals"]:
        print("No deals yet. The negotiator logs every buyer it answers here.")
        return
    by_item = {}
    for d in data["deals"].values():
        by_item.setdefault(d["item"], []).append(d)
    order = {"pickup set": 0, "agreed": 1, "countered": 2, "final offer": 3, "holding": 4, "answered": 5,
             "backup": 6}
    print(f"DEALS   {len(data['deals'])} buyers on {len(by_item)} items   ({fmt_dt(now)})")
    for item, ds in sorted(by_item.items()):
        holder = holder_of(item, data, now, tz)
        print()
        print(item + (f"   SPOKEN FOR: {holder['buyer']} ({holder['status']}, {usd(holder.get('price'))})"
                      if holder else ""))
        for d in sorted(ds, key=lambda d: order.get(d.get("status"), 9)):
            bits = [d.get("status", "")]
            if d.get("price"):
                bits.append(f"at {usd(d['price'])}")
            if d.get("offers"):
                bits.append("offered " + ", ".join(usd(o) for o in d["offers"]))
            if d.get("my_prices"):
                bits.append("you said " + ", ".join(usd(p) for p in d["my_prices"]))
            if d.get("status") == "backup" and d.get("backup_offer"):
                bits.append(f"would pay {usd(d['backup_offer'])}")
            if d.get("status") == "agreed":
                at = parse_when(d.get("updated"), tz)
                if at and now - at > timedelta(hours=24):
                    bits.append("no pickup time in 24 hours, so it's free for other buyers")
            if d.get("pickup"):
                w = parse_when(d["pickup"], tz)
                bits.append(f"pickup {fmt_dt(w) if w else d['pickup']}")
                if w and w < now - timedelta(hours=3) and d.get("status") == "pickup set":
                    bits.append("PICKUP PASSED: did it sell? `sold`, or `fell-through`")
            print(f"  {d['buyer'][:22]:<22} " + " · ".join(bits))


def cmd_fell_through(args):
    rows = read_items()
    row = find_item(args.item, rows, strict=True)
    if not row:
        raise Problem(f"No item matches \"{args.item}\".")
    data = load_deals()
    freed = []
    for d in data["deals"].values():
        if d["item"] == row["item"] and d.get("status") in ("pickup set", "agreed") and \
                (not args.buyer or d["buyer"].lower().startswith(args.buyer.lower())):
            d["status"] = "fell through"
            freed.append(d["buyer"])
    save_deals(data)
    backups = [d for d in data["deals"].values() if d["item"] == row["item"] and d.get("status") == "backup"]
    backups.sort(key=lambda d: -(d.get("backup_offer") or 0))
    print(f"FREED    {row['item']}" + (f" (was {', '.join(freed)})" if freed else " (no deal was held)"))
    if backups:
        print("BACKUPS  " + ", ".join(f"{d['buyer']} ({usd(d['backup_offer'])})" if d.get("backup_offer")
                                       else d["buyer"] for d in backups))
        print("NEXT     Ask the seller before messaging a backup: they were told you'd write if it fell through.")


# ---------------------------------------------------------------- pickups

def fold(line):
    out, b = [], line.encode("utf-8")
    while len(b) > 74:
        cut = 74
        while cut > 1 and (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode("utf-8"))
        b = b[cut:]
    out.append(b.decode("utf-8"))
    return "\r\n ".join(out)


def ics_text(start, minutes, title, where, note, uid):
    utc = start.astimezone(timezone.utc)
    end = utc + timedelta(minutes=minutes)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def esc(s):
        return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//marketplace-agent-skill//market.py//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "BEGIN:VEVENT", f"UID:{uid}@marketplace-agent-skill",
             f"DTSTAMP:{stamp}", f"DTSTART:{utc.strftime('%Y%m%dT%H%M%SZ')}", f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",
             f"SUMMARY:{esc(title)}", f"LOCATION:{esc(where)}", f"DESCRIPTION:{esc(note)}",
             "BEGIN:VALARM", "TRIGGER:-PT60M", "ACTION:DISPLAY", f"DESCRIPTION:{esc(title)}", "END:VALARM",
             "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", f"DESCRIPTION:{esc(title)}", "END:VALARM",
             "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(fold(x) for x in lines) + "\r\n"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "item").lower()).strip("-")[:40] or "item"


def write_pickup_ics(item, buyer, when, where, price, seller, minutes=20, path=None):
    pay = payment_words(seller)
    title = f"Marketplace pickup: {item} ({buyer})"
    note = (f"{buyer} is coming for {item}" + (f" at {usd(price)}" if price else "") + f". Payment: {pay}. "
            "Count the cash, or check the payment shows in your own app, before you hand it over.")
    PICKUPS.mkdir(parents=True, exist_ok=True)
    path = Path(path).expanduser() if path else PICKUPS / f"{slug(item)}-{when.strftime('%Y%m%d-%H%M')}.ics"
    path.write_text(ics_text(when, minutes, title, where, note,
                             slug(item + "-" + buyer) + when.strftime("-%Y%m%d%H%M")), encoding="utf-8")
    return path


def zone_name(tz):
    return getattr(tz, "key", None) or datetime.now(tz).strftime("%Z")


def cmd_slots(args):
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    if not seller.get("free"):
        raise Problem("No free times in seller.md yet. Ask when they're free for pickups, then save it with "
                      "`rule \"Free for pickups\" \"weekdays 18-21, sat 9-13\"`.")
    booked = booked_times(load_deals(), tz)
    wins = free_windows(seller, now, days=args.days)
    print(f"FREE FOR PICKUPS  next {args.days} days · {zone_name(tz)} · from \"{seller.get('free')}\"")
    if not wins:
        print("  Nothing free in that time. Widen the free times in seller.md, or look further ahead (--days).")
    for d, a, b in wins:
        taken = [w for w in booked if w.date() == d and a <= w.hour * 60 + w.minute < b]
        note = ("   booked: " + ", ".join(clock(w.hour * 60 + w.minute) for w in taken)) if taken else ""
        print(f"  {DAYS[d.weekday()]} {d.strftime('%b')} {d.day:<3} {span(a, b)}{note}")
    print(f"WHERE             {seller.get('spot') or '(no pickup spot set: ask for a public spot)'}")


def cmd_pickup(args):
    seller = read_seller()
    tz = zone(seller)
    now = now_in(tz)
    rows = read_items()
    row = find_item(args.item, rows, strict=True)
    item = row["item"] if row else args.item.strip()
    when = parse_when(args.when, tz)
    if not when:
        raise Problem("Give the time as YYYY-MM-DD HH:MM, like \"2026-12-18 18:30\".")
    data = load_deals()
    key = deal_key(item, args.buyer)
    inside, clash = fits(when, seller, booked_times(data, tz, skip=key))
    kind, spot = spot_for(item, seller)
    where = args.where or (spot if kind == "spot" and spot else "your place (you send the address yourself)"
                           if kind == "home" else "(no pickup spot set)")
    d = data["deals"].setdefault(key, {"item": item, "buyer": args.buyer, "my_prices": [], "offers": [],
                                       "history": []})
    price = money(args.price) if args.price else d.get("price")
    d.update(status="pickup set", pickup=when.strftime("%Y-%m-%d %H:%M"), where=where,
             updated=now.strftime("%Y-%m-%d %H:%M"))
    if price:
        d["price"] = price
    d.setdefault("history", []).append({"at": d["updated"], "move": "PICKUP", "price": price, "text": ""})
    save_deals(data)
    path = write_pickup_ics(item, args.buyer, when, where, price, seller, args.minutes, args.ics)
    print(f"PICKUP BOOKED  {item} · {args.buyer}" + (f" · {usd(price)}" if price else ""))
    print(f"WHEN           {fmt_dt(when)} ({args.minutes} min)")
    print(f"WHERE          {where}")
    print(f"PAYMENT        {payment_words(seller)}")
    if when < now:
        print("NOTE           That time has already passed.")
    if not inside:
        print("NOTE           That's outside your free times in seller.md. Fine if you agreed it.")
    for c in clash:
        print(f"NOTE           You've another pickup at {fmt_dt(c)}.")
    print(f"CALENDAR       {path}  (reminders 1 hour and 15 minutes before)")
    if kind == "home" and not args.where:
        print("YOU            Send them your address yourself. The negotiator never sends it.")


# ---------------------------------------------------------------- items, rules, status

def cmd_items(args):
    rows = read_items()
    if not rows:
        print("No items yet. /mp-list adds each one when it writes the listing.")
        return
    seller = read_seller()
    today = now_in(zone(seller)).date()
    print(f"ITEMS   {len(rows)}   ({ITEMS})")
    for r in rows:
        days = f"up {(today - r['listed']).days} days" if r.get("listed") and r["status"] == "listed" else ""
        print(f"  {r['item'][:34]:<34} {usd(r['list']):>7}  lowest {usd(r['lowest']):>7}  {r['status']:<13} {days}")


def cmd_item(args):
    rows = read_items()
    row = None
    for r in rows:
        if r["item"].strip().lower() == args.name.strip().lower():
            row = r
    if row is None and not args.new:
        row = find_item(args.name, rows)
    if row is None:
        row = {"item": args.name.strip(), "list": None, "lowest": None, "status": "ready to post", "listed": None,
               "last_drop": None}
        rows.append(row)
        verb = "Added"
    else:
        verb = "Updated"
    if args.rename:
        row["item"] = args.rename.strip()
    if args.list is not None:
        row["list"] = money(args.list)
    if args.lowest is not None:
        row["lowest"] = money(args.lowest)
    if args.status:
        row["status"] = norm_status(args.status)
        if row["status"] == "listed" and not row.get("listed") and not args.listed:
            row["listed"] = now_in(zone(read_seller())).date()
    if args.listed:
        row["listed"] = parse_day(args.listed)
    if args.last_drop:
        row["last_drop"] = parse_day(args.last_drop)
    if row.get("list") is not None and row.get("lowest") is not None and row["lowest"] > row["list"]:
        raise Problem(f"The lowest ({usd(row['lowest'])}) can't be above the price ({usd(row['list'])}).")
    write_items(rows)
    print(f"{verb}: {row['item']} · {usd(row['list'])} · lowest {usd(row['lowest'])} (private) · {row['status']}")


def cmd_rule(args):
    label = set_rule(args.name, args.value)
    print(f"Saved in seller.md: {label}: {args.value}")


def cmd_status(args):
    seller = read_seller()
    rows = read_items()
    tz = zone(seller)
    print(f"MARKETPLACE SETUP   {HOME}")
    if not seller["_found"]:
        print("SELLER.MD      missing: ask the setup questions (pickup spot, free times, payment), then save them.")
    for key in ("spot", "free", "payment", "holds", "big", "delivery", "shipping", "trades", "drops", "autopilot",
                "voice"):
        value = seller.get(key) or ""
        flag = ""
        if key in ("spot", "free") and not value:
            flag = "   <- needed before the negotiator replies"
        if key in ("delivery", "shipping", "trades") and not value:
            value = "(not set: it asks you when a buyer asks)"
        print(f"  {LABELS[key]:<16} {value}{flag}")
    if seller.get("free"):
        wins = free_windows(seller, now_in(tz), limit=2)
        print(f"  {'Next free':<16} {', '.join(day_label(d, now_in(tz).date(), False) + ' ' + span(a, b) for d, a, b in wins) or 'none in the next 5 days'}")
    print(f"ITEMS          {len(rows)}")
    for r in rows:
        gaps = [g for g, ok in (("no price", r["list"] is not None), ("no lowest", r["lowest"] is not None)) if not ok]
        print(f"  {r['item'][:34]:<34} {r['status']:<13} {', '.join(gaps)}".rstrip())
    ready = bool(seller.get("spot") and seller.get("free") and rows)
    auto = says_yes(seller.get("autopilot"))
    print(f"NEGOTIATOR     {'ready' if ready else 'not ready'} · autopilot {'ON' if auto else 'OFF (practice: drafts only)'}")


# ---------------------------------------------------------------- price drops

def drop_plan(seller):
    """'10% every 7 days, never under the lowest' -> {"pct": 10, "amount": None, "every": 7}. None means no drops."""
    text = (seller.get("drops") or DEFAULTS["drops"]).lower()
    if says_no(text):
        return None
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    amt = re.search(r"\$\s?(\d+)|(\d+)\s*(?:dollars|bucks)", text)
    every = re.search(r"(\d+)\s*days?", text)
    weeks = re.search(r"(\d+)\s*weeks?", text)
    days = int(every.group(1)) if every else int(weeks.group(1)) * 7 if weeks else 7
    if pct:
        return {"pct": float(pct.group(1)), "amount": None, "every": days, "text": text}
    if amt:
        return {"pct": None, "amount": float(amt.group(1) or amt.group(2)), "every": days, "text": text}
    return {"pct": 10.0, "amount": None, "every": days, "text": text}


def cmd_relist(args):
    seller = read_seller()
    tz = zone(seller)
    today = now_in(tz).date()
    rows = read_items()
    plan = drop_plan(seller)
    if args.done:
        row = find_item(args.done, rows, strict=True)
        if not row:
            raise Problem(f"No item matches \"{args.done}\".")
        new = money(args.to) if args.to else next_drop(row, plan)
        if new is None:
            raise Problem(f"{row['item']} has no price drop due (or it's at your lowest).")
        if row.get("lowest") is not None and new < row["lowest"]:
            raise Problem(f"{usd(new)} is under your lowest for {row['item']} ({usd(row['lowest'])}). Not changed.")
        holder = holder_of(row["item"], load_deals(), now_in(tz), tz)
        if holder:
            raise Problem(f"{row['item']} is spoken for: {holder.get('buyer')} ({holder.get('status')}, "
                          f"{usd(holder.get('price'))}). No price change while a buyer has it.")
        old = row["list"]
        row["list"], row["last_drop"] = new, today
        write_items(rows)
        print(f"Saved: {row['item']} {usd(old)} -> {usd(new)} on {today.isoformat()}.")
        changed = set_listing_price(row["item"], new)
        if changed:
            print(f"LISTING  {changed.name} now says {usd(new)}.")
        print("FACEBOOK Change it on the listing too: Marketplace > Your listings > the listing > Edit > Price > "
              "Update (the relister does it in Chrome when it's connected).")
        return
    if plan is None:
        print("Your plan is no price drops (seller.md). The relister will only remind you to renew.")
    listed = [r for r in rows if r["status"] == "listed"]
    print(f"RELIST   {len(listed)} listed · plan: {(seller.get('drops') or DEFAULTS['drops'])}   ({today.isoformat()})")
    if not listed:
        print("  Nothing listed. Mark items listed when they're up: `item NAME --status listed`.")
        return
    due_any = False
    deals, now = load_deals(), now_in(tz)
    for r in listed:
        holder = holder_of(r["item"], deals, now, tz)
        if holder:
            print(f"  {r['item'][:30]:<30} spoken for: {holder.get('buyer')} ({holder.get('status')}) · no drop "
                  "while a buyer has it")
            continue
        if not r.get("listed"):
            print(f"  {r['item'][:30]:<30} no listed date: set it with `item NAME --listed YYYY-MM-DD`")
            continue
        up = (today - r["listed"]).days
        since = (today - (r.get("last_drop") or r["listed"])).days
        every = plan["every"] if plan else 7
        new = next_drop(r, plan)
        at_floor = r.get("lowest") is not None and r["list"] is not None and r["list"] <= r["lowest"]
        if since < every:
            print(f"  {r['item'][:30]:<30} up {up} days · {usd(r['list'])} · next drop in {every - since} days")
            continue
        due_any = True
        if at_floor or new is None:
            print(f"  {r['item'][:30]:<30} up {up} days · at your lowest ({usd(r['list'])}) · DUE: renew it, "
                  "a new first photo or title, bundle it, or cross-post it")
        else:
            print(f"  {r['item'][:30]:<30} up {up} days · DUE: {usd(r['list'])} -> {usd(new)}, then renew if "
                  "Facebook offers it")
    if not due_any:
        print("  Nothing due today.")


def next_drop(row, plan):
    if row.get("list") is None or plan is None:
        return None
    price = row["list"]
    floor = row.get("lowest") if row.get("lowest") is not None else 0
    s = step(price)
    if plan.get("amount"):
        new = price - plan["amount"]
    else:
        new = min(r_near(price * (1 - plan["pct"] / 100), s), price - s)
    new = max(new, floor)
    return new if new < price else None


# ---------------------------------------------------------------- sales

SALE_COLS = ["date", "item", "price", "asked", "lowest", "where", "paid", "buyer", "days_listed"]


def cmd_sold(args):
    seller = read_seller()
    tz = zone(seller)
    today = now_in(tz).date()
    rows = read_items()
    row = find_item(args.item, rows, strict=True)
    item = row["item"] if row else args.item.strip()
    when = parse_day(args.date) if args.date else today
    price = money(args.price)
    if price is None:
        raise Problem("Give the price it sold for, like --price 65.")
    days = (when - row["listed"]).days if row and row.get("listed") else ""
    new = not SALES.exists()
    HOME.mkdir(parents=True, exist_ok=True)
    with SALES.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(SALE_COLS)
        w.writerow([when.isoformat(), item, f"{price:.2f}", f"{row['list']:.2f}" if row and row.get("list") else "",
                    f"{row['lowest']:.2f}" if row and row.get("lowest") is not None else "", args.where or "Marketplace",
                    f"{money(args.paid):.2f}" if args.paid else "", args.buyer or "", days])
    if row:
        row["status"] = "sold"
        write_items(rows)
    data = load_deals()
    others = []
    for d in data["deals"].values():
        if d["item"] != item:
            continue
        if args.buyer and d["buyer"].lower().startswith(args.buyer.lower()):
            d["status"] = "sold"
        elif d.get("status") not in ("told sold", "walked", "sold"):
            others.append(d["buyer"])
    save_deals(data)
    print(f"SOLD   {item} · {usd(price)} · {args.where or 'Marketplace'} · {when.isoformat()}" +
          (f" · {days} days after listing" if days != "" else ""))
    if args.paid:
        print(f"PROFIT {usd(price - money(args.paid))} (you paid {usd(money(args.paid))})")
    posted = posted_on(item)
    where = (args.where or "Marketplace").strip()
    on_fb = where.lower().startswith(("marketplace", "facebook"))
    others_sites = ", ".join(s for s in re.split(r",\s*", posted) if s and s.lower() != where.lower()) if posted else ""
    if others_sites:
        print(f"TAKE IT DOWN   It's also posted on: {others_sites}. Mark it sold or delete it there.")
    elif not posted:
        print("TAKE IT DOWN   Anywhere else you listed it (eBay, OfferUp, Craigslist): mark it sold or delete it.")
    print("FACEBOOK       " + ("Mark it sold on Marketplace (your listing > Mark as sold)." if on_fb else
                             f"It sold on {where}: take the Marketplace listing down too (your listing > Mark as sold, "
                             "or Delete)."))
    if others:
        print(f"OTHER BUYERS   {', '.join(others)}: the negotiator tells them it's sold next time they write.")


def listing_file(item):
    """The item's listing in listings/: named after it, or the one that mentions it."""
    path = LISTINGS / f"{slug(item)}.md"
    if path.exists():
        return path
    if not LISTINGS.exists():
        return None
    words = [w for w in re.findall(r"[a-z0-9]+", item.lower()) if len(w) > 1][:3]
    for p in sorted(LISTINGS.glob("*.md")):
        text = p.read_text(encoding="utf-8", errors="replace").lower()
        if item.lower() in text or (words and all(w in p.stem for w in words)):
            return p
    return None


def posted_on(item):
    p = listing_file(item)
    if not p:
        return ""
    m = re.search(r"^\s*(?:POSTED ON|Posted on)\s*:?\s*(.+)$", p.read_text(encoding="utf-8", errors="replace"), re.M)
    if not m:
        return ""
    sites = [s.strip() for s in re.split(r"[,;]", m.group(1)) if s.strip()]
    return ", ".join(s for s in sites if not s.lower().startswith(("marketplace", "facebook")))


def set_listing_price(item, price):
    """Keep the PRICE line of the item's listing file in step with items.md."""
    p = listing_file(item)
    if not p:
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    new, n = re.subn(r"^(\s*PRICE\s+)\$?[\d,]+(?:\.\d\d)?", lambda m: m.group(1) + usd(price), text, count=1, flags=re.M)
    if n:
        p.write_text(new, encoding="utf-8")
        return p
    return None


def read_sales():
    if not SALES.exists():
        return []
    with SALES.open(newline="", encoding="utf-8") as f:
        out = []
        for r in csv.DictReader(f):
            r["price"] = money(r.get("price"))
            r["asked"] = money(r.get("asked"))
            r["paid"] = money(r.get("paid"))
            r["date"] = parse_day(r.get("date"))
            try:
                r["days_listed"] = int(r.get("days_listed") or "")
            except ValueError:
                r["days_listed"] = None
            if r["price"] is not None and r["date"]:
                out.append(r)
        return out


def cmd_sales(args):
    sales = read_sales()
    label = "all time"
    if args.month:
        sales = [s for s in sales if s["date"].strftime("%Y-%m") == args.month]
        label = args.month
    elif args.year:
        sales = [s for s in sales if s["date"].year == int(args.year)]
        label = args.year
    rows = read_items()
    still = [r for r in rows if r["status"] in ("listed", "ready to post", "pending")]
    print(f"SALES   {label}")
    if not sales:
        print("  Nothing sold yet in that time. Log a sale with `sold --item NAME --price P`.")
    else:
        total = sum(s["price"] for s in sales)
        print(f"SOLD           {len(sales)} item{'s' * (len(sales) != 1)} for {usd(total)}")
        asked = [s for s in sales if s["asked"]]
        if asked:
            pct = sum(s["price"] for s in asked) / sum(s["asked"] for s in asked) * 100
            print(f"VS ASKING      {pct:.0f}% of your asking prices, on average")
        timed = [s for s in sales if s["days_listed"] is not None]
        if timed:
            fast = min(timed, key=lambda s: s["days_listed"])
            print(f"TIME TO SELL   {sum(s['days_listed'] for s in timed) / len(timed):.0f} days on average · "
                  f"fastest: {fast['item']} ({fast['days_listed']} days)")
        best = max(sales, key=lambda s: s["price"])
        print(f"BIGGEST SALE   {best['item']} for {usd(best['price'])}")
        flips = [s for s in sales if s["paid"] is not None]
        if flips:
            profit = sum(s["price"] - s["paid"] for s in flips)
            print(f"FLIPS          {len(flips)} flipped for {usd(profit)} profit (paid {usd(sum(s['paid'] for s in flips))})")
        months = {}
        for s in sales:
            months.setdefault(s["date"].strftime("%Y-%m"), []).append(s["price"])
        if len(months) > 1:
            print("BY MONTH       " + " · ".join(f"{k}: {usd(sum(v))}" for k, v in sorted(months.items())))
        print()
        for s in sorted(sales, key=lambda s: s["date"], reverse=True)[:args.last]:
            extra = f" (asked {usd(s['asked'])})" if s["asked"] and s["asked"] != s["price"] else ""
            print(f"  {s['date'].isoformat()}  {s['item'][:32]:<32} {usd(s['price']):>8}{extra}  {s.get('where') or ''}")
    if still:
        worth = sum(r["list"] or 0 for r in still)
        print(f"STILL FOR SALE {len(still)} item{'s' * (len(still) != 1)}, {usd(worth)} at your prices")
    print(f"FILE           {SALES}  (opens in any spreadsheet app)")


# ---------------------------------------------------------------- bundles

def cmd_bundle(args):
    rows = read_items()
    parts = []
    for name in args.items or []:
        row = find_item(name, rows, strict=True)
        if not row:
            raise Problem(f"No item matches \"{name}\". Add it first, or use --prices \"name=price/lowest\".")
        if row["list"] is None:
            raise Problem(f"{row['item']} has no price yet.")
        parts.append((row["item"], row["list"], row["lowest"]))
    for spec in args.prices or []:
        m = re.match(r"\s*(.+?)\s*=\s*\$?([\d.,]+)\s*(?:/\s*\$?([\d.,]+))?\s*$", spec)
        if not m:
            raise Problem(f"Couldn't read \"{spec}\". Use \"name=price\" or \"name=price/lowest\".")
        parts.append((m.group(1), money(m.group(2)), money(m.group(3)) if m.group(3) else None))
    if len(parts) < 2:
        raise Problem("A bundle needs at least 2 things.")
    n = len(parts)
    total = sum(p for _, p, _ in parts)
    floor = sum(lo for _, _, lo in parts if lo is not None)
    off = args.discount if args.discount is not None else (10 if n <= 3 else 20 if n <= 9 else 25)
    s = step(total)
    price = r_near(total * (1 - off / 100), s)
    if floor and price < floor:
        price = r_up(floor, s)
    price = min(price, total)
    lowest = max(r_down(price * 0.85, s), math.ceil(floor) if floor else 0)
    lowest = min(lowest, price)
    print(f"BUNDLE   {args.name} · {n} things")
    for name, p, lo in parts:
        print(f"  {name[:40]:<40} {usd(p):>7}" + (f"   lowest {usd(lo)}" if lo is not None else ""))
    print(f"SEPARATELY     {usd(total)}")
    print(f"LIST IT AT     {usd(price)}   (buyers save {usd(total - price)}, about {round((1 - price / total) * 100)}%)")
    print(f"LOWEST         {usd(lowest)}   private" + ("; never under what you'd take for each one" if floor else ""))
    if args.add:
        if find_item(args.name, rows) and any(r["item"].lower() == args.name.lower() for r in rows):
            raise Problem(f"There's already an item called {args.name}.")
        rows.append({"item": args.name, "list": price, "lowest": lowest, "status": "ready to post", "listed": None,
                     "last_drop": None})
        for name, _, _ in parts:
            row = find_item(name, rows)
            if row and row["item"] != args.name and row["status"] in ("ready to post", "listed"):
                row["status"] = "bundled"
        write_items(rows)
        print(f"SAVED          Added \"{args.name}\" to your items; the things in it are marked bundled.")


# ---------------------------------------------------------------- flips

def flip_math(buy, sold, where="local", ship=0.0, fee=None, extra=0.0):
    kept, dropped = trim(sold)
    resale = median(kept)
    if where == "ebay":
        pct = 13.6 if fee is None else fee
        fees = resale * pct / 100 + (0.40 if resale > 10 else 0.30)
        cost = ship
    elif where == "shipped":
        pct = 10.0 if fee is None else fee
        fees = max(resale * pct / 100, 0.80)
        cost = ship
    else:
        pct = 0.0 if fee is None else fee
        fees = resale * pct / 100
        cost = 0.0
    net = resale - fees - cost - extra
    profit = net - buy
    roi = profit / buy * 100 if buy else float("inf")
    if profit < 20 or roi < 30:
        verdict = "PASS"
    elif profit < 40 or roi < 50:
        verdict = "THIN"
    elif profit >= 75 and roi >= 100:
        verdict = "GREAT"
    else:
        verdict = "GOOD"
    # The most to pay and still clear a good flip (40 dollars and half your money back on top).
    cap = r_down(min(net - 40, net / 1.5), step(max(buy, 1)))
    cap = cap if cap > 0 else None
    target = cap if verdict in ("PASS", "THIN") else None
    return {"cap": cap, "resale": resale, "low": min(kept), "high": max(kept), "n": len(kept), "dropped": dropped,
            "fees": fees, "fee_pct": pct, "cost": cost, "extra": extra, "net": net, "profit": profit, "roi": roi,
            "verdict": verdict, "offer": target}


def cmd_flip(args):
    sold = [money(s) for s in args.sold if money(s)]
    if not sold:
        raise Problem("Give what it actually sold for: --sold 120 135 110 (real sold listings, not asking prices).")
    buy = money(args.buy)
    r = flip_math(buy, sold, args.where, money(args.ship) or 0, args.fee, money(args.extra) or 0)
    print(f"FLIP CHECK   {args.item or 'this'} · buy at {usd(buy)}")
    print(f"IT SELLS FOR   {usd(round(r['resale']))} typically ({r['n']} real sales, {usd(r['low'])} to {usd(r['high'])})"
          + (f"; left out {', '.join(usd(d) for d in r['dropped'])}" if r["dropped"] else ""))
    where = {"local": "locally (cash, no fees)", "ebay": f"on eBay ({r['fee_pct']:g}% + order fee)",
             "shipped": f"on Marketplace with shipping ({r['fee_pct']:g}% fee)"}[args.where]
    print(f"SELLING IT     {where}: fees {usd(round(r['fees'], 2))}" +
          (f", shipping {usd(r['cost'])}" if r["cost"] else "") + (f", other costs {usd(r['extra'])}" if r["extra"] else ""))
    print(f"PROFIT         {usd(round(r['profit']))} ({r['roi']:.0f}% on what you pay)")
    print(f"VERDICT        {r['verdict']}" + (f": worth it at {usd(r['offer'])} or less" if r["offer"] else ""))
    if r["n"] < 4:
        print(f"NOTE           Only {r['n']} real sales. Find more before you buy.")
    if args.where == "ebay" and args.fee is None:
        print("NOTE           eBay's fee depends on the category (13.6% is most). Check ebay.com/help selling fees.")


def cmd_flips(args):
    path = Path(args.file).expanduser()
    if not path.exists():
        raise Problem(f"No file at {path}.")
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 3:
            continue
        title, asking = cells[0], money(cells[1])
        sold = [money(x) for x in re.findall(r"\$?\d[\d,]*(?:\.\d{1,2})?", cells[2]) if money(x)]
        link = cells[3] if len(cells) > 3 else ""
        note = cells[4] if len(cells) > 4 else ""
        if not asking or not sold:
            continue
        r = flip_math(asking, sold, args.where, money(args.ship) or 0, args.fee, money(args.extra) or 0)
        out.append((r, title, asking, link, note))
    rank = {"GREAT": 0, "GOOD": 1, "THIN": 2, "PASS": 3}
    out.sort(key=lambda x: (rank[x[0]["verdict"]], -x[0]["profit"]))
    print(f"FLIP FINDER   {len(out)} checked · selling {args.where} · best first")
    for r, title, asking, link, note in out:
        cap = r.get("cap")
        pay = ("" if not cap else " · fine at the asking price" if cap >= asking else f" · pay up to {usd(cap)}")
        print(f"  {r['verdict']:<5} {usd(round(r['profit'])):>6} profit  {title[:38]:<38} asking {usd(asking):>6} · "
              f"sells for {usd(round(r['resale']))} ({r['n']} sales){pay}" + (f" · {note}" if note else ""))
        if link:
            print(f"        {link}")
    good = [x for x in out if x[0]["verdict"] in ("GOOD", "GREAT")]
    print(f"WORTH A LOOK   {len(good)}" + ("" if good else ": nothing clears the bar today. Try other searches."))


# ---------------------------------------------------------------- the house scan

def cmd_worth(args):
    path = Path(args.file).expanduser()
    if not path.exists():
        raise Problem(f"No file at {path}.")
    items = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("|")]
        name = cells[0]
        low = money(cells[1]) if len(cells) > 1 else None
        high = money(cells[2]) if len(cells) > 2 else None
        size = (cells[3] if len(cells) > 3 else "").lower() or ("big" if is_big(name) else "small")
        note = cells[4] if len(cells) > 4 else ""
        if low is None and high is None:
            mid = None
        else:
            low = low if low is not None else high
            high = high if high is not None else low
            mid = (low + high) / 2
        if mid is None:
            verdict = "CHECK"
        elif "big" in size:
            verdict = "SELL" if mid >= 30 else "GIVE AWAY"
        elif mid >= 25:
            verdict = "SELL"
        elif mid >= 3:
            verdict = "BUNDLE"
        else:
            verdict = "DONATE"
        if re.search(r"\b(safety|recall|recalled|expired|expiry|expires|expiration|unsure|not allowed)\b", note.lower()):
            verdict = "CHECK"
        items.append({"name": name, "low": low, "high": high, "mid": mid, "size": size, "note": note,
                      "verdict": verdict})
    order = {"SELL": 0, "BUNDLE": 1, "CHECK": 2, "GIVE AWAY": 3, "DONATE": 4}
    items.sort(key=lambda x: (order[x["verdict"]], -(x["mid"] or 0)))
    sell = [i for i in items if i["verdict"] == "SELL"]
    bundle = [i for i in items if i["verdict"] == "BUNDLE"]
    lo = sum(i["low"] for i in sell) + sum(i["low"] for i in bundle) * 0.8
    hi = sum(i["high"] for i in sell) + sum(i["high"] for i in bundle) * 0.8
    title = args.room or path.stem
    print(f"HOUSE SCAN   {title} · {len(items)} things seen")
    print(f"WORTH SELLING  about {usd(r_down(lo, 5))} to {usd(r_up(hi, 5))}: {len(sell)} to sell on their own"
          + (f", {len(bundle)} to bundle" if bundle else ""))
    for i in items:
        rng = f"{usd(i['low'])}-{usd(i['high'])}" if i["mid"] is not None and i["low"] != i["high"] else usd(i["low"])
        print(f"  {i['verdict']:<9} {i['name'][:38]:<38} {rng if i['mid'] is not None else '?':>11}  {i['size']}"
              + (f" · {i['note']}" if i["note"] else ""))
    if sell:
        top = sell[:3]
        print("START WITH     " + " · ".join(i["name"] for i in top) + "   (the most money for the least work)")
    if bundle:
        print(f"BUNDLE         {len(bundle)} small things, about {usd(math.floor(sum(i['low'] for i in bundle) * 0.8))}"
              f" to {usd(math.ceil(sum(i['high'] for i in bundle) * 0.8))} as a lot (/mp-bundle)")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="The Marketplace agent skill's tool.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")
    sub.add_parser("items")
    p = sub.add_parser("item")
    p.add_argument("name")
    p.add_argument("--list")
    p.add_argument("--lowest")
    p.add_argument("--status")
    p.add_argument("--listed")
    p.add_argument("--last-drop", dest="last_drop")
    p.add_argument("--rename")
    p.add_argument("--new", action="store_true", help="always add a new row")
    p = sub.add_parser("rule")
    p.add_argument("name")
    p.add_argument("value")
    p = sub.add_parser("plan")
    p.add_argument("inbox")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("check")
    p.add_argument("n", type=int)
    p.add_argument("text", nargs="?")
    p = sub.add_parser("sent")
    p.add_argument("n", type=int)
    p.add_argument("--text")
    sub.add_parser("deals")
    sub.add_parser("report")
    p = sub.add_parser("fell-through")
    p.add_argument("item")
    p.add_argument("--buyer")
    p = sub.add_parser("slots")
    p.add_argument("--days", type=int, default=5)
    p = sub.add_parser("pickup")
    p.add_argument("--item", required=True)
    p.add_argument("--buyer", required=True)
    p.add_argument("--when", required=True)
    p.add_argument("--where")
    p.add_argument("--price")
    p.add_argument("--minutes", type=int, default=20)
    p.add_argument("--ics")
    p = sub.add_parser("relist")
    p.add_argument("--done")
    p.add_argument("--to")
    p = sub.add_parser("sold")
    p.add_argument("--item", required=True)
    p.add_argument("--price", required=True)
    p.add_argument("--where")
    p.add_argument("--paid")
    p.add_argument("--buyer")
    p.add_argument("--date")
    p = sub.add_parser("sales")
    p.add_argument("--month")
    p.add_argument("--year")
    p.add_argument("--last", type=int, default=10)
    p = sub.add_parser("bundle")
    p.add_argument("name")
    p.add_argument("--items", nargs="*")
    p.add_argument("--prices", nargs="*")
    p.add_argument("--discount", type=float)
    p.add_argument("--add", action="store_true")
    p = sub.add_parser("flip")
    p.add_argument("--buy", required=True)
    p.add_argument("--sold", nargs="+", required=True)
    p.add_argument("--item")
    p.add_argument("--where", choices=["local", "ebay", "shipped"], default="local")
    p.add_argument("--ship")
    p.add_argument("--fee", type=float)
    p.add_argument("--extra")
    p = sub.add_parser("flips")
    p.add_argument("file")
    p.add_argument("--where", choices=["local", "ebay", "shipped"], default="local")
    p.add_argument("--ship")
    p.add_argument("--fee", type=float)
    p.add_argument("--extra")
    p = sub.add_parser("worth")
    p.add_argument("file")
    p.add_argument("--room")
    args = ap.parse_args()
    handlers = {"status": cmd_status, "items": cmd_items, "item": cmd_item, "rule": cmd_rule, "plan": cmd_plan,
                "check": cmd_check, "sent": cmd_sent, "deals": cmd_deals, "report": cmd_report, "fell-through": cmd_fell_through,
                "slots": cmd_slots, "pickup": cmd_pickup, "relist": cmd_relist, "sold": cmd_sold,
                "sales": cmd_sales, "bundle": cmd_bundle, "flip": cmd_flip, "flips": cmd_flips, "worth": cmd_worth}
    if not args.cmd:
        ap.print_help()
        return
    if args.cmd != "flip":
        RUNS.mkdir(parents=True, exist_ok=True)
    try:
        handlers[args.cmd](args)
    except Problem as e:
        print(f"STOPPED  {e}")
        sys.exit(2)


if __name__ == "__main__":
    main()
