#!/usr/bin/env python3
"""Keep sitemap.xml in step with the generated PedalEditor pages.

- Every available pedal's page and every brand page with available pedals has
  an entry (new ones are appended).
- An entry's lastmod moves to today only when its page's content changed
  (ignoring the footer "Updated" date) versus git HEAD — a date-only
  regeneration does not touch lastmod.
- Pages for withheld pedals are never listed.
"""

import datetime
import os
import re
import subprocess

import site_data as sd
import build_brand_pages as bbp

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "sitemap.xml")
BASE = "https://meaningfulsound.net/"
DATE_RE = re.compile(r"Updated \d{1,2} \w+ \d{4}|<lastmod>[^<]*</lastmod>")


def page_file(loc):
    rel = loc[len(BASE):]
    return os.path.join(HERE, rel, "index.html") if rel else os.path.join(HERE, "index.html")


def changed(path):
    rel = os.path.relpath(path, HERE)
    try:
        old = subprocess.run(["git", "-C", HERE, "show", f"HEAD:{rel}"],
                             capture_output=True, check=True, text=True).stdout
    except subprocess.CalledProcessError:
        return True  # new page
    return DATE_RE.sub("", old) != DATE_RE.sub("", open(path).read())


def main():
    today = datetime.date.today().isoformat()
    s = open(PATH).read()
    plan, _ = bbp.brand_plan()
    want = {}
    for b in plan:
        if b["cards"]:
            want[f"{sd.SITE}{b['slug']}/"] = ("weekly", "0.8")
            for _pid, _n, slug, _l in b["cards"]:
                want[f"{sd.SITE}{b['slug']}/{slug}/"] = ("monthly", "0.7")
    withheld_locs = {f"{sd.SITE}{sd.PEDALS[p]['brandSlug']}/{sd.PEDALS[p]['pedalSlug']}/" for p in sd.WITHHELD}

    present = set(re.findall(r"<loc>([^<]+)</loc>", s))
    bumped = added = 0

    def bump(m):
        nonlocal bumped
        block, loc = m.group(0), m.group(1)
        if loc.startswith(sd.SITE) and os.path.exists(page_file(loc)) and changed(page_file(loc)):
            new = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{today}</lastmod>", block)
            bumped += new != block
            return new
        return block

    s = re.sub(r"<url>\s*<loc>([^<]+)</loc>.*?</url>", bump, s, flags=re.S)
    for loc in withheld_locs & present:
        s = re.sub(r"\s*<url>\s*<loc>%s</loc>.*?</url>" % re.escape(loc), "", s, flags=re.S)
    new_rows = []
    for loc, (freq, pri) in want.items():
        if loc not in present:
            new_rows.append(f"  <url><loc>{loc}</loc><lastmod>{today}</lastmod>"
                            f"<changefreq>{freq}</changefreq><priority>{pri}</priority></url>")
            added += 1
    if new_rows:
        s = s.replace("</urlset>", "\n".join(new_rows) + "\n</urlset>")
    open(PATH, "w").write(s)
    print(f"sitemap.xml: {added} added, {bumped} lastmod bumped")


if __name__ == "__main__":
    main()
