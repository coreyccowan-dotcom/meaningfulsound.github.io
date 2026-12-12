#!/usr/bin/env python3
"""Regenerate every PedalEditor page from the release manifest, then check.

Normally run by ~/Developer/PedalEditor/scripts/release_site.py, which exports
site-data/pedaleditor-manifest.json and sets PEDALEDITOR_PROFILE_SNAPSHOT.
Running it by hand needs both. Exits non-zero if any generator or the
checker fails — the site is not publishable until it passes.
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = [
    "build_brand_pages.py",    # brand pages (also defines the per-pedal lines)
    "build_pedal_pages.py",    # per-pedal pages
    "build_profiles_page.py",  # /PedalEditor/profiles/
    "build_reference_page.py", # /PedalEditor/reference/
    "build_landing.py",        # gen: regions of /PedalEditor/index.html
    "build_llms.py",           # gen: regions of llms.txt / llms-full.txt
    "build_sitemap.py",        # entries + lastmod (must run after the pages)
    "check_site.py",           # refuses anything that disagrees with the manifest
]

for step in STEPS:
    print(f"== {step}")
    r = subprocess.run([sys.executable, step], cwd=HERE)
    if r.returncode != 0:
        sys.exit(f"{step} failed")
print("== all steps passed")
