#!/usr/bin/env python3
"""Refuse to publish a PedalEditor site that disagrees with the release manifest.

    python3 check_site.py        (exit 1 on any problem; run by build_all.py)

Checks:
  1. Headline counts on every summary surface equal the manifest.
  2. Every available pedal has a page that says it shipped; no page outside
     the available set says it shipped.
  3. Numbers in hand-written brand-page lines ("N controls", "N preset slots")
     match the released profile — the brand-page re-derive pass (CLAUDE.md
     'Weekly release' 2b), done by machine.
  4. Withheld brands appear only on their own explanatory brand page.
  5. Every JSON-LD block and sitemap.xml parse.
  6. The copy rules (the app repo's scripts/copy_lint.py) pass on every
     generated PedalEditor page and the llms files — including the product-fact
     rules (platforms, privacy posture).
  7. Every pedal and brand is spelled the way its profile spells it
     (copy_lint.lint_names) — a crawler counts two spellings as two things.
"""

import glob
import json
import os
import re
import sys
import xml.dom.minidom

import site_data as sd
import build_brand_pages as bbp

HERE = os.path.dirname(os.path.abspath(__file__))
APP_REPO = os.environ.get("PEDALEDITOR_REPO", os.path.expanduser("~/Developer/PedalEditor"))
sys.path.insert(0, os.path.join(APP_REPO, "scripts"))
import copy_lint  # noqa: E402

problems = []

# Hand-line numbers the checker can't settle mechanically. Each entry says why;
# clear it once the dossier question is answered.
KNOWN_SLOT_MISMATCH = {
    "chasebliss-blooper": "line separates 16 loop slots (profile hardwareSlots=16) from 122 MIDI "
                          "preset slots — open question in dossiers/chasebliss/blooper.md",
}


def fail(msg):
    problems.append(msg)


def read(rel):
    return open(os.path.join(HERE, rel)).read()


def expect(rel, pattern, n, label):
    found = [int(x) for x in re.findall(pattern, read(rel))]
    if not found:
        fail(f"{rel}: no '{label}' count found (pattern {pattern!r})")
    for x in found:
        if x != n:
            fail(f"{rel}: {label} says {x}, manifest says {n}")


def main():
    n, m = sd.N_AVAILABLE, sd.N_RELEASING
    plan, _ = bbp.brand_plan()

    # 1. headline counts
    expect("PedalEditor/profiles/index.html", r"Available Now &mdash; (\d+) pedals", n, "available")
    expect("PedalEditor/profiles/index.html", r"Built &amp; Releasing &mdash; (\d+) pedals", m, "releasing")
    expect("PedalEditor/index.html", r"(\d+) pedals from ", n, "meta description")
    expect("PedalEditor/index.html", r"(\d+) pedals supported across", n, "JSON-LD")
    expect("PedalEditor/reference/index.html", r"<p>(\d+) profiles\. Each one", n, "reference")
    expect("llms.txt", r"(\d+) in the app today", n, "llms.txt")
    expect("llms-full.txt", r"(\d+) pedal profiles are in the app today", n, "llms-full.txt")
    for b in plan:
        rel = f"PedalEditor/{b['slug']}/index.html"
        page = read(rel)
        got = re.findall(r"Available Now &mdash; (\d+) pedals?", page)
        if b["cards"] and got != [str(len(b["cards"]))]:
            fail(f"{rel}: Available Now {got}, manifest {len(b['cards'])}")
        for x in re.findall(r"(\d+) available now\.", page):
            if int(x) != len(b["cards"]):
                fail(f"{rel}: '{x} available now', manifest {len(b['cards'])}")

    # 2. pages vs status
    for pid in sd.AVAILABLE:
        r = sd.row(pid)
        rel = f"PedalEditor/{r['brandSlug']}/{r['pedalSlug']}/index.html"
        if not os.path.exists(os.path.join(HERE, rel)):
            fail(f"available pedal {pid} has no page ({rel})")
        elif "audited before it shipped" not in read(rel):
            fail(f"{rel}: available pedal's page doesn't say it shipped")
    for pid, r in sd.PEDALS.items():
        if r["status"] == "available":
            continue
        rel = f"PedalEditor/{r['brandSlug']}/{r['pedalSlug']}/index.html"
        if os.path.exists(os.path.join(HERE, rel)) and "audited before it shipped" in read(rel):
            fail(f"{rel}: says it shipped, but {pid} is {r['status']} in this release")

    # 3. hand-written numbers vs the released profile
    for b in plan:
        for pid, _name, _slug, line in b["cards"]:
            r = sd.row(pid)
            ctl = re.findall(r"(\d+) controls\b", line)
            if len(ctl) == 1 and int(ctl[0]) != r["controls"]:
                fail(f"{b['slug']}: line for {pid} says {ctl[0]} controls, profile has {r['controls']}")
            slots = re.findall(r"(\d+) preset slots\b", line)
            if (len(slots) == 1 and r["presetSlots"] and int(slots[0]) != r["presetSlots"]
                    and pid not in KNOWN_SLOT_MISMATCH):
                fail(f"{b['slug']}: line for {pid} says {slots[0]} preset slots, profile has {r['presetSlots']}")

    # 4 + 6. withheld brands and copy rules
    files = sorted(glob.glob(os.path.join(HERE, "PedalEditor", "**", "index.html"), recursive=True))
    files += [os.path.join(HERE, "llms.txt"), os.path.join(HERE, "llms-full.txt"),
              os.path.join(HERE, "index.html")]  # the studio page describes PedalEditor too
    canon = copy_lint.canon_from_rows(sd.PROFILES.values())
    withheld_dirs = [os.path.join(HERE, "PedalEditor", s) + os.sep for s in sd.WITHHELD_BRAND_SLUGS]
    for f in files:
        rel = os.path.relpath(f, HERE)
        if "/_mockup/" in f or "/privacy/" in f or "/guides/" in f:
            continue
        own_page = any(f == d + "index.html" for d in withheld_dirs)
        if any(f.startswith(d) for d in withheld_dirs) and not own_page:
            fail(f"{rel}: page for a withheld pedal exists — delete it")
            continue
        raw = open(f).read()
        text = copy_lint.to_text(raw) if f.endswith(".html") else raw
        allow = ("Eventide is pulled",) if own_page else ()
        for p in copy_lint.lint(text, rel, allow=allow):
            fail(p)
        # 7. one spelling per pedal and brand, the profile's (copy_lint.lint_names)
        for p in copy_lint.lint_names(text, rel, canon):
            fail(p)

    # 5. structured data
    for f in files:
        if not f.endswith(".html"):
            continue
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', open(f).read(), re.S):
            try:
                json.loads(block)
            except ValueError as e:
                fail(f"{os.path.relpath(f, HERE)}: JSON-LD does not parse: {e}")
    try:
        xml.dom.minidom.parse(os.path.join(HERE, "sitemap.xml"))
    except Exception as e:
        fail(f"sitemap.xml does not parse: {e}")

    for p in problems:
        print("FAIL " + p)
    print(f"check_site: {len(problems)} problem(s) — manifest {sd.VERSION} "
          f"({n} available, {m} releasing, {len(sd.WITHHELD)} withheld)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
