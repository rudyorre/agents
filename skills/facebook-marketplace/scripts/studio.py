#!/usr/bin/env python3
"""The photo studio's helper: gets photos ready, writes the edit prompt, the check list and a side-by-side page.

  python3 studio.py prep photo1.HEIC photo2.jpg --item "Beats Studio3"   JPEG copies ready to upload (HEIC converted)
  python3 studio.py prompt --look white                                  the edit prompt (white, gray, wood or floor)
  python3 studio.py check --item "Beats Studio3" --flaws "scuff on the right ear cup" "worn headband"
  python3 studio.py page --item "Beats Studio3" original.jpg=studio-1.jpg ...   a page to compare them side by side

Plain Python 3, nothing to install. Files go in ~/.local/share/marketplace/photos/<item>/ (or $MARKETPLACE_HOME).
"""
import argparse
import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("MARKETPLACE_HOME") or (Path.home() / ".local" / "share" / "marketplace")).expanduser()

LOOKS = {
    "white": "a clean, seamless pure white studio background",
    "gray": "a smooth, seamless light gray studio background",
    "wood": "a plain light wood tabletop against a soft white wall",
    "floor": "a plain light floor against a plain white wall, like a simple photo studio",
}

# The prompt never names the item or any flaw: image models add what a prompt names.
PROMPT = (
    "Turn this photo into a clean, professional product photo of the item in it. "
    "Keep the item, and any accessories shown with it, exactly as they are: the same shape, size, proportions, "
    "color, material, logos, text, buttons and parts, and every scratch, scuff, mark, stain and sign of wear "
    "exactly where it is. Do not repair, clean, restyle, sharpen or replace anything, and do not add or remove "
    "any part or accessory. Change only the background and the light: put it on {look}, with soft, even studio "
    "light and a gentle, natural shadow under it. Show the whole item, centered, with a little space around it. "
    "Add nothing that isn't in the original photo: no props, no text, no hands."
)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "item").lower()).strip("-")[:40] or "item"


def folder(item):
    path = HOME / "photos" / slug(item)
    path.mkdir(parents=True, exist_ok=True)
    return path


def size_of(path):
    if sys.platform != "darwin":
        return ""
    try:
        out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True,
                             text=True, timeout=30).stdout
        w = re.search(r"pixelWidth:\s*(\d+)", out)
        h = re.search(r"pixelHeight:\s*(\d+)", out)
        return f"{w.group(1)}x{h.group(1)}" if w and h else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def cmd_prep(args):
    out = folder(args.item)
    ready = []
    for i, name in enumerate(args.photos, 1):
        src = Path(name).expanduser()
        if not src.exists():
            print(f"MISSING  {src}")
            continue
        ext = src.suffix.lower()
        if ext in (".jpg", ".jpeg", ".png"):
            ready.append(src)
            continue
        if ext in (".heic", ".heif", ".webp", ".tif", ".tiff"):
            if sys.platform != "darwin" or not shutil.which("sips"):
                print(f"CONVERT  {src.name}: save it as a JPEG first (open it and export as JPEG).")
                continue
            dest = out / f"original-{i}.jpg"
            subprocess.run(["sips", "-s", "format", "jpeg", str(src), "--out", str(dest)], capture_output=True,
                           timeout=60)
            if dest.exists():
                ready.append(dest)
            else:
                print(f"CONVERT  {src.name} didn't convert. Save it as a JPEG first.")
            continue
        print(f"SKIP     {src.name}: not a photo this can use (JPEG, PNG or HEIC).")
    print(f"READY TO UPLOAD   {len(ready)} photo{'s' * (len(ready) != 1)} of {args.item}")
    for p in ready:
        mb = p.stat().st_size / 1_000_000
        dims = size_of(p)
        print(f"  {p}   {mb:.1f} MB{'   ' + dims if dims else ''}")
    print(f"STUDIO PHOTOS GO IN   {out}/studio-1.jpg, studio-2.jpg ...")
    print("THE ORIGINALS        stay where they are, untouched. They go in the listing too.")


def cmd_prompt(args):
    print(PROMPT.format(look=LOOKS[args.look]))


def cmd_check(args):
    print(f"CHECK EACH STUDIO PHOTO AGAINST ITS ORIGINAL   {args.item}")
    print("  [ ] Same item: shape, proportions, color and material all match")
    print("  [ ] Logos, text, buttons and parts: same places, same words, nothing new, nothing missing")
    flaws = "; ".join(args.flaws) if args.flaws else "every mark you can see in the original"
    print(f"  [ ] Every flaw the original shows is still there, in the same place: {flaws}")
    print("  [ ] Nothing added or taken away: no new props or parts, and every accessory in the original is there")
    print("  [ ] Nothing cut off: the whole item is in the frame")
    print("  [ ] It doesn't look newer, cleaner or better than it is")
    print("ANY BOX UNTICKED   Don't use it. Keep the seller's original photo instead, and say why.")


def cmd_page(args):
    out = folder(args.item)
    rows = []
    for pair in args.pairs:
        if "=" not in pair:
            print(f"SKIP     {pair}: use original=studio")
            continue
        a, b = (Path(x).expanduser().resolve() for x in pair.split("=", 1))
        rows.append((a, b))
    if not rows:
        print("STOPPED  Nothing to show. Give pairs like original.jpg=studio-1.jpg")
        sys.exit(2)
    cells = "\n".join(
        f'<div class="pair"><figure><img src="{html.escape(a.as_uri())}"><figcaption>Your photo</figcaption></figure>'
        f'<figure><img src="{html.escape(b.as_uri())}"><figcaption>Studio photo</figcaption></figure></div>'
        for a, b in rows)
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(args.item)}: studio photos</title>
<style>
body {{ font: 16px/1.4 -apple-system, system-ui, sans-serif; margin: 24px; color: #1d1d1f; background: #f5f5f7; }}
h1 {{ font-size: 22px; margin: 0 0 4px; }} p {{ margin: 0 0 20px; color: #555; }}
.pair {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 28px; }}
figure {{ margin: 0; background: #fff; border-radius: 12px; padding: 12px; }}
img {{ width: 100%; height: 420px; object-fit: contain; display: block; }}
figcaption {{ text-align: center; margin-top: 8px; font-weight: 600; }}
</style></head><body>
<h1>{html.escape(args.item)}: your photos and the studio versions</h1>
<p>Check each pair: same item, same marks and wear, nothing added. Prefer your untouched originals by default—AI-edited
studio photos can trigger Facebook's "AI content" badge on listings.</p>
{cells}
</body></html>
"""
    path = out / "compare.html"
    path.write_text(page, encoding="utf-8")
    print(f"PAGE     {path}")
    print(f"OPEN IT  open \"{path}\"" if sys.platform == "darwin" else "OPEN IT  double-click it")


def main():
    ap = argparse.ArgumentParser(description="The photo studio's helper.")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("prep")
    p.add_argument("photos", nargs="+")
    p.add_argument("--item", required=True)
    p = sub.add_parser("prompt")
    p.add_argument("--look", choices=sorted(LOOKS), default="white")
    p = sub.add_parser("check")
    p.add_argument("--item", required=True)
    p.add_argument("--flaws", nargs="*")
    p = sub.add_parser("page")
    p.add_argument("pairs", nargs="+")
    p.add_argument("--item", required=True)
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return
    {"prep": cmd_prep, "prompt": cmd_prompt, "check": cmd_check, "page": cmd_page}[args.cmd](args)


if __name__ == "__main__":
    main()
