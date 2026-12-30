"""The single source of PedalEditor catalog facts for every site generator.

Reads site-data/pedaleditor-manifest.json, which is written by the app repo's
scripts/export_site_manifest.py from the git commit of a released build. Never
edit the manifest by hand, and never re-introduce a hand-typed available list
here: the old AVAILABLE_IDS / AVAILABLE_PREFIXES drifted a whole build behind
and promoted unaudited profiles by prefix.

Profile JSON (for per-pedal detail) is read from the snapshot directory the
exporter wrote, passed in as PEDALEDITOR_PROFILE_SNAPSHOT. It is never read
from the app repo's working tree — that carries unreleased edits — and it is
never copied into this repo (profile JSON is the product).

Run everything through the app repo's scripts/release_site.py, which sets both.
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(HERE, "site-data", "pedaleditor-manifest.json")
FREE_ID = "custom-midi"

with open(MANIFEST_PATH) as _fh:
    MANIFEST = json.load(_fh)

PROFILES = {r["id"]: r for r in MANIFEST["profiles"]}
FACTS = MANIFEST.get("facts", {})
VERSION = MANIFEST.get("version")

# Pedals only — 128 Knobs is not a pedal and is never counted as one.
PEDALS = {pid: r for pid, r in PROFILES.items() if pid != FREE_ID}
AVAILABLE = {pid for pid, r in PEDALS.items() if r["status"] == "available"}
RELEASING = {pid for pid, r in PEDALS.items() if r["status"] == "releasing"}
WITHHELD = {pid for pid, r in PEDALS.items() if r["status"] == "withheld"}
WITHHELD_BRAND_SLUGS = {PEDALS[p]["brandSlug"] for p in WITHHELD}

N_AVAILABLE = len(AVAILABLE)
N_RELEASING = len(RELEASING)


def is_available(pid):
    return pid in AVAILABLE


def is_withheld(pid):
    return pid in WITHHELD


def status(pid):
    return PROFILES[pid]["status"] if pid in PROFILES else None


def row(pid):
    return PROFILES[pid]


def brand(pid):
    """(prefix, site brand slug, display brand name)."""
    r = PROFILES[pid]
    return r["brandPrefix"], r["brandSlug"], r["brandName"]


def pedal_slug(pid):
    return PROFILES[pid]["pedalSlug"]


def pedal_href(pid, from_depth=1):
    """Relative URL of a pedal's page, or None when it has none.
    from_depth=1 for pages one level under /PedalEditor/ (profiles/, reference/)."""
    r = PROFILES.get(pid)
    if not r:
        return None
    page = os.path.join(HERE, "PedalEditor", r["brandSlug"], r["pedalSlug"], "index.html")
    if not os.path.exists(page):
        return None
    return "../" * from_depth + f'{r["brandSlug"]}/{r["pedalSlug"]}/'


def by_brand(statuses=("available",)):
    """{brand display name: [row, ...]} for pedals in the given statuses, brands
    and pedals sorted case-insensitively."""
    out = {}
    for pid, r in PEDALS.items():
        if r["status"] in statuses:
            out.setdefault(r["brandName"], []).append(r)
    return {b: sorted(v, key=lambda r: r["name"].lower())
            for b, v in sorted(out.items(), key=lambda kv: kv[0].lower())}


def profile_dir():
    d = os.environ.get("PEDALEDITOR_PROFILE_SNAPSHOT")
    if not d or not os.path.isdir(d):
        raise SystemExit(
            "PEDALEDITOR_PROFILE_SNAPSHOT is not set to a snapshot directory.\n"
            "Run the site build through ~/Developer/PedalEditor/scripts/release_site.py."
        )
    return d


def load_profile(pid):
    with open(os.path.join(profile_dir(), pid + ".json")) as fh:
        return json.load(fh)


def price(key):
    """USD price string for a live (APPROVED) IAP, else None. An IAP that has
    not cleared review is not purchasable and is never printed."""
    p = FACTS.get("prices", {}).get(key)
    if not p or p.get("state") != "APPROVED":
        return None
    return p["usd"]


# Launch brands lead every brand list; everything else follows alphabetically.
LEAD_BRANDS = ["Strymon", "Walrus Audio", "Meris", "UAFX", "Line 6", "Chase Bliss", "Hologram"]


def available_brands():
    names = {PEDALS[p]["brandName"] for p in AVAILABLE}
    lead = [b for b in LEAD_BRANDS if b in names]
    return lead + sorted(names - set(lead), key=str.lower)


def brand_list(sep=", ", last=" and "):
    names = available_brands()
    return names[0] if len(names) == 1 else sep.join(names[:-1]) + last + names[-1]


def platform_sentence():
    """Where the app runs, from the live App Store page (never typed)."""
    mac = FACTS.get("mac")
    if mac is None:
        raise SystemExit("manifest has no store-page facts — export without --no-network")
    if mac.get("available") and mac.get("appleSiliconOnly"):
        return "Available on iPhone, iPad and Apple Silicon Macs."
    if mac.get("available"):
        return "Available on iPhone, iPad and Mac."
    return "Available on iPhone and iPad."


def mac_name():
    """'Apple Silicon Mac' or 'Mac', from the live App Store page (never typed).
    copy_lint refuses a bare 'Mac' while facts.mac.appleSiliconOnly is true."""
    mac = FACTS.get("mac") or {}
    return "Apple Silicon Mac" if mac.get("appleSiliconOnly") else "Mac"


def replace_region(text, name, content, path="?"):
    """Swap the text between <!-- gen:name --> and <!-- /gen:name -->."""
    import re as _re
    pat = _re.compile(r"(<!-- gen:%s -->)(.*?)(<!-- /gen:%s -->)" % (name, name), _re.S)
    if len(pat.findall(text)) != 1:
        raise SystemExit(f"{path}: expected exactly one gen:{name} region")
    return pat.sub(lambda m: m.group(1) + content + m.group(3), text)


def today():
    import datetime as _dt
    return _dt.date.today().strftime("%-d %B %Y")


SITE = "https://meaningfulsound.net/PedalEditor/"


def brand_count_phrase(plan, link=True):
    """'Strymon (21), UAFX (14), …, Line 6 (DL4 MkII, M13, …)' — counts for
    multi-pedal brands, pedal names for single-pedal ones, largest first."""
    import html as _html
    parts = []
    rows = [(b, len(b["cards"])) for b in plan if b["cards"]]
    rows.sort(key=lambda t: (-t[1], available_brands().index(t[0]["brand"])
                             if t[0]["brand"] in available_brands() else 999))
    for b, n in rows:
        if n == 1:
            pid, name, slug, _ = b["cards"][0]
            nm = _html.unescape(name).replace("‑", "-")
            inner = f"[{nm}]({SITE}{b['slug']}/{slug}/)" if link else nm
            parts.append(f"{PEDALS[b['cards'][0][0]]['brandName']} ({inner})")
        else:
            parts.append(f"{PEDALS[b['cards'][0][0]]['brandName']} ({n})")
    return ", ".join(parts[:-1]) + " and " + parts[-1]
