#!/usr/bin/env python3
"""Regenerate the manifest-driven regions of PedalEditor/index.html.

The page is hand-written; only the regions between <!-- gen:NAME --> markers
are rewritten here: meta description, JSON-LD, the Speaks Fluent rows, the
More Coming Soon pipeline, the platforms sentence and the footer date. Every
number and pedal name in those regions comes from site_data (the manifest).
"""

import html
import json
import os

import site_data as sd
import build_brand_pages as bbp

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "PedalEditor", "index.html")


def meta(n):
    return (f'<meta name="description" content="PedalEditor is a MIDI controller for guitar pedals on '
            f'iPhone, iPad and Apple Silicon Mac, over Bluetooth, Wi-Fi or USB. It keeps every preset in one '
            f'library across brands and changes the whole board when the song changes. {n} pedals from '
            f'{html.escape(sd.brand_list())}, each built from the manufacturer\'s manual and audited.">')


def jsonld(n):
    f = sd.FACTS
    offers = [{"@type": "Offer", "name": "Download", "price": "0", "priceCurrency": "USD",
               "description": f"Free download with in-app purchases. Includes a {f['trialDays']}-day trial."}]
    for key, name in (("allProfiles", "All Profiles"), ("singleProfile", "Single pedal profile")):
        p = sd.price(key)
        if p:
            offers.append({"@type": "Offer", "name": name, "price": p, "priceCurrency": "USD"})
    os_parts = []
    if f.get("iosMin"):
        os_parts.append(f"iOS {f['iosMin']}")
    if f.get("ipadosMin"):
        os_parts.append(f"iPadOS {f['ipadosMin']}")
    mac = f.get("mac", {})
    if mac.get("available") and not mac.get("designedForIPad"):
        os_parts.append(f"macOS {mac['macosMin']}")
    d = {
        "@context": "https://schema.org",
        "@type": "MobileApplication",
        "@id": sd.SITE + "#app",
        "name": "PedalEditor",
        "applicationCategory": "MusicApplication",
        "operatingSystem": ", ".join(os_parts),
        "description": (
            "PedalEditor is a MIDI controller for guitar pedals over Bluetooth LE, Wi-Fi (RTP-MIDI) or USB. "
            "It keeps every preset in one library across brands and changes the whole board by song "
            f"and song section. {n} pedals supported across {sd.brand_list()}, each profile built "
            "from the manufacturer's manual and audited before release."
            + (" Also runs on Apple Silicon Macs as the iPad app." if mac.get("designedForIPad") else "")),
        "url": sd.SITE,
        "downloadUrl": f["appStoreUrl"],
        "publisher": {"@type": "Organization", "name": "Meaningful Sound"},
        "offers": offers,
    }
    return ('<script type="application/ld+json">\n'
            + json.dumps(d, indent=2, ensure_ascii=False) + '\n</script>')


def fluent(plan):
    out = []
    for b in plan:
        if not b["cards"]:
            continue
        links = " &middot; ".join(f'<a href="{b["slug"]}/{slug}/">{name}</a>'
                                  for _pid, name, slug, _ in b["cards"])
        row = ('  <div class="brand">\n'
               f'    <a class="brand-name" href="{b["slug"]}/"><span class="name">{sd.PEDALS[b["cards"][0][0]]["brandName"]}</span></a>\n'
               f'    <span class="list">{links}</span>\n')
        if b["soon"]:
            names = " &middot; ".join(html.escape(r["name"]) for r in b["soon"])
            row += f'    <span class="soon"><span class="label">Coming Soon</span>{names}</span>\n'
        out.append(row + '  </div>')
    return "\n" + "\n".join(out) + "\n"


def pipeline():
    out = []
    for brand, rows in sd.by_brand(("releasing",)).items():
        names = " &middot; ".join(html.escape(r["name"]) for r in rows)
        out.append('    <div class="pipeline-row">\n'
                   f'      <span class="pipeline-brand">{html.escape(brand)}</span>\n'
                   f'      <span class="pipeline-list">{names}</span>\n'
                   '    </div>')
    return "\n" + "\n".join(out) + "\n"


def main():
    plan, _ = bbp.brand_plan()
    n = sd.N_AVAILABLE
    s = open(PAGE).read()
    s = sd.replace_region(s, "meta", meta(n), PAGE)
    s = sd.replace_region(s, "jsonld", jsonld(n), PAGE)
    s = sd.replace_region(s, "fluent", fluent(plan), PAGE)
    s = sd.replace_region(s, "pipeline", pipeline(), PAGE)
    s = sd.replace_region(s, "platforms", sd.platform_sentence(), PAGE)
    s = sd.replace_region(s, "updated", f'<span class="updated">Updated {sd.today()}</span>', PAGE)
    open(PAGE, "w").write(s)
    print(f"wrote PedalEditor/index.html  ({n} available, {sd.N_RELEASING} releasing)")


if __name__ == "__main__":
    main()
