#!/usr/bin/env python3
"""Regenerate the PedalEditor regions of llms.txt and llms-full.txt.

Studio and other-app text stays hand-written; only <!-- gen:NAME --> regions
are rewritten, from site_data (the release manifest).
"""

import html
import os

import site_data as sd
import build_brand_pages as bbp

HERE = os.path.dirname(os.path.abspath(__file__))


def plain(s):
    return html.unescape(s).replace("‑", "-")


def summary(plan):
    n, m = sd.N_AVAILABLE, sd.N_RELEASING
    return (
        "\n- [PedalEditor](https://meaningfulsound.net/PedalEditor/): A wireless editor for MIDI guitar "
        "pedals. From an iPhone, iPad or Apple Silicon Mac it recalls presets and edits parameters over "
        "Bluetooth LE MIDI or Wi-Fi (RTP-MIDI), using Program Change and Control Change; USB is supported "
        "too. It works with pedals from any brand, including the ones the manufacturer never made an editor "
        "for. Every supported pedal has a profile built from the manufacturer's manual: "
        f"{n} in the app today, from {sd.brand_count_phrase(plan)}. A further {m} profiles are already "
        "built and releasing on a rolling basis — every one is checked against the manufacturer's "
        "published MIDI implementation before it ships. The complete list of both is published. Presets "
        "live in one cross-brand library and follow songs, song sections and setlists. "
        f"[App Store]({sd.FACTS['appStoreUrl']}).\n")


def brands(plan):
    out = []
    for b in plan:
        if not b["cards"]:
            continue
        url = f"{sd.SITE}{b['slug']}/"
        links = [f"[{plain(name)}]({url}{slug}/)" for _pid, name, slug, _ in b["cards"]]
        k, soon = len(links), len(b["soon"])
        if soon == 0 and k > 1:
            tail = f"All {k} {b['brand']} pedals — " + ", ".join(links) + "."
        else:
            lst = links[0] if k == 1 else ", ".join(links[:-1]) + " and " + links[-1]
            tail = f"{lst} available" + (f"; {soon} more built and releasing." if soon else ".")
        out.append(f"- [Speaks Fluent {b['brand']}]({url}): {tail}")
    return "\n" + "\n".join(out) + "\n"


def supported(plan):
    return (f"\n{sd.N_AVAILABLE} pedal profiles are in the app today, from "
            f"{sd.brand_count_phrase(plan, link=False)}. A further {sd.N_RELEASING} are built and "
            "releasing on a rolling basis.\n")


def main():
    plan, _ = bbp.brand_plan()
    p = os.path.join(HERE, "llms.txt")
    s = open(p).read()
    s = sd.replace_region(s, "pe-summary", summary(plan), p)
    s = sd.replace_region(s, "pe-brands", brands(plan), p)
    open(p, "w").write(s)
    p = os.path.join(HERE, "llms-full.txt")
    s = open(p).read()
    s = sd.replace_region(s, "pe-supported", supported(plan), p)
    open(p, "w").write(s)
    print(f"wrote llms.txt, llms-full.txt  ({sd.N_AVAILABLE} available)")


if __name__ == "__main__":
    main()
