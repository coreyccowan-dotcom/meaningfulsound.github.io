#!/usr/bin/env python3
"""Regenerate a per-pedal page for every available and releasing profile.

    python3 build_pedal_pages.py

What is available / releasing / withheld comes from the release manifest
(site_data). Per-pedal one-liners come from build_brand_pages.brand_plan()
(no new copy is authored here). Everything else is read from the released
profile snapshot — never the app repo's working tree.

Page order (Corey, 2027-01-01): the pedal's name, then the app on iPad and
iPhone, then what the app does, then the MIDI reference. MIDI data is GEO
support, never the lead. Every reference section renders only when the
released profile holds the data for it; nothing is a placeholder.

Available pedals get the full reference (machines, CC chart, presets, tempo,
connecting, FAQ, sources). Releasing pedals get the opening, the devices and
the machine list only — their profiles haven't been audited, so the site
doesn't publish their MIDI data as checked.

Videos: site-data/videos.json maps profile id -> YouTube video id. A pedal
with no entry gets no Watch section (no placeholder on the site, 2027-01-02).

Emits: PedalEditor/{brand-slug}/{pedal-slug}/index.html
"""

import datetime
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "PedalEditor")
SITE = "https://meaningfulsound.net/PedalEditor"
APP_STORE = "https://apps.apple.com/us/app/pedaleditor/id6761016084"
VIDEOS_PATH = os.path.join(HERE, "site-data", "videos.json")

sys.path.insert(0, HERE)
import site_data
import build_brand_pages as bbp

e = html.escape

# Preset capture ("Capture All Presets") sends each Program Change and records
# the CCs the pedal answers with, so it only works on pedals that send their
# state back. Listed only where that was checked against the shipped code and
# the manual; the profile's supportsBidirectional flag alone is not enough.
VERIFIED_CAPTURE = {"strymon-bigsky"}


def _soon_lede(profile):
    """Factual-only one-liner synthesised from the JSON for pedals that don't
    yet carry hand-authored brand-page copy. Mirrors the shape of the
    hand-written ledes: machines, controls, preset slots, clock support."""
    rows, total = machine_rows(profile)
    machines_n = len(rows)
    bits = []
    if machines_n > 1:
        bits.append(f"{machines_n} machines, {total} controls")
    else:
        bits.append(f"{total} controls")
    presets = profile.get("presetSlots") or profile.get("hardwareSlots")
    if isinstance(presets, int) and presets > 0:
        bits.append(f"{presets} preset slots")
    # MIDI clock / tap tempo flags live in a few places across the schema;
    # we check the ones that exist on today's profiles.
    takes_clock = bool(profile.get("takesMidiClock"))
    takes_tap = bool(profile.get("takesTapTempo"))
    if takes_clock and takes_tap:
        bits.append("takes MIDI clock or tap")
    elif takes_clock:
        bits.append("takes MIDI clock")
    elif takes_tap:
        bits.append("takes tap tempo")
    return ". ".join(s[0].upper() + s[1:] if s else s for s in bits) + "."


def load_brand_copy():
    """Return {pid: (display_name, one_liner, is_available)}."""
    out = {}
    plan, _todos = bbp.brand_plan()
    for b in plan:
        for pid, name, _slug, line in b["cards"]:
            out[pid] = (name, line, True)
        for r in b["soon"]:
            out[r["id"]] = (html.escape(r["name"]), _soon_lede(load_profile(r["id"])), False)
    return out


def load_profile(pid):
    return site_data.load_profile(pid)


def load_videos():
    if not os.path.exists(VIDEOS_PATH):
        return {}
    with open(VIDEOS_PATH) as fh:
        v = json.load(fh)
    for pid, vid in v.items():
        if not re.fullmatch(r"[\w-]{11}", vid or ""):
            raise SystemExit(f"site-data/videos.json: {pid} is not an 11-character YouTube id: {vid!r}")
    return v


def machine_rows(profile):
    """Return [(machine_name, control_count), ...] and the total control count."""
    rows = []
    total = len(profile.get("globalParameters", []))
    for cat in profile.get("effectCategories", []):
        for alg in cat.get("algorithms", []):
            params = len(alg.get("parameters", []))
            rows.append((alg.get("name", cat.get("name", "?")), params))
            total += params
    return rows, total


def _category_is_preset_browser(cat):
    if cat.get("tag", {}).get("role") == "preset-browser":
        return True
    algs = cat.get("algorithms", [])
    return bool(algs) and all(a.get("tag", {}).get("role") == "preset-browser" for a in algs)


def is_preset_browser_profile(profile):
    """True when every effectCategory is a Program-Change recall surface
    rather than an editable effect — e.g. Line 6 M9/M13/M5."""
    cats = profile.get("effectCategories", [])
    return bool(cats) and all(_category_is_preset_browser(c) for c in cats)


def preset_browser_block(profile, globals_n):
    parts = ['<div class="pb">']
    for cat in profile.get("effectCategories", []):
        pcr = cat.get("pcRange")
        count = (pcr["end"] - pcr["start"] + 1) if pcr else len(cat.get("algorithms", []))
        parts.append(f'<h3>{count} &middot; {e(cat.get("name", ""))}</h3>')
        desc = cat.get("description", "").strip()
        if desc:
            parts.append(f'<p>{e(desc)}</p>')
    parts.append(f'<p class="globals-line">Plus <strong>{globals_n} infrastructure control{"" if globals_n == 1 else "s"}</strong> '
                 '&mdash; tap tempo, expression routing, bypass mode, looper transport, MIDI channel, and the rest.</p></div>')
    return "\n".join(parts)


def simple_machine_list(rows, total_controls, globals_n, display_name):
    """The releasing-page machine list (names and counts, no MIDI data)."""
    lis = "".join(
        f'<li><span>{e(name)}</span><span class="n">{n} control{"s" if n != 1 else ""}</span></li>' if n
        else f'<li><span>{e(name)}</span></li>' for name, n in rows)
    if not lis:
        lis = f'<li><span>{display_name}</span><span class="n">{globals_n} controls</span></li>'
    return (f'<div class="pb"><ul class="mlist">{lis}</ul>'
            f'<p class="globals-line">Plus <strong>{globals_n} global control{"" if globals_n == 1 else "s"}</strong> '
            'shared across every machine &mdash; tap tempo, expression, bypass mode, MIDI channel, and the rest.</p></div>')


def find_shot(pedal_slug, kind):
    """Site-relative path (from a pedal page) to a screenshot, or None."""
    for ext in ("png", "jpg", "jpeg", "webp"):
        rel = f"screenshots/{kind}/{pedal_slug}.{ext}"
        if os.path.isfile(os.path.join(OUT_ROOT, rel)):
            return rel
    return None


def strip_html(s):
    s = html.unescape(s)
    s = s.replace("’", "'").replace("‑", "-")
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()


CSS = r"""
:root{
  --sand:#e8dfc8; --sand-deep:#ded2b6; --cream:#f4eee1; --paper:#faf6ec;
  --ink:#3a2a1e; --ink-soft:#6b5644; --muted:#8d7a63;
  --terracotta:#c0553a; --gold:#8a6f3d; --line:#d3c6a8;
  --serif:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"Times New Roman",serif;
  --sans:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Helvetica,Arial,sans-serif;
  --mono:"SF Mono",ui-monospace,Menlo,monospace;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:56px}
html,body{margin:0;padding:0;background:var(--sand);color:var(--ink)}
body{font-family:var(--sans);line-height:1.6;-webkit-font-smoothing:antialiased}
img{max-width:100%;display:block}
a{color:inherit}

.banner{width:100%;background:var(--sand)}
.banner img{width:100%;height:auto}

.opening{max-width:1240px;margin:0 auto;padding:0 40px;text-align:center}
.title-card{padding:56px 0 8px;border-bottom:1px solid var(--line)}
h1{font-family:var(--serif);font-size:3.3em;line-height:1.04;letter-spacing:-1px;margin:0 0 12px;font-weight:700}
h1 .brand{display:block;font-size:.36em;letter-spacing:4px;text-transform:uppercase;font-family:var(--sans);
  color:var(--gold);font-weight:600;margin-bottom:10px}
.lede{font-size:1.18em;color:var(--ink-soft);margin:0 auto 30px;max-width:40em;font-weight:300}
.pill{display:inline-block;padding:10px 20px;border-radius:999px;font-size:.9em;font-weight:600;
  text-decoration:none;border:1px solid var(--ink);color:var(--ink);background:transparent;
  transition:background .15s ease,color .15s ease}
.pill:hover{background:var(--ink);color:var(--cream)}
.pill.filled{background:var(--terracotta);border-color:var(--terracotta);color:#fff}
.pill.filled:hover{background:#a8452e;border-color:#a8452e}
.links{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:8px;justify-content:center}

h2{font-family:var(--sans);font-weight:700;text-transform:uppercase;font-size:.72em;letter-spacing:3px;
  color:var(--gold);margin:62px 0 8px;display:flex;align-items:center;gap:16px}
h2::after{content:"";flex:1;height:1px;background:var(--line)}
.opening h2{margin:62px 0 22px}
.opening h2::before{content:"";flex:1;height:1px;background:var(--line)}
.h2sub{font-family:var(--serif);font-size:1.6em;font-weight:700;margin:0 0 14px;letter-spacing:-.3px;line-height:1.2}
main p{color:var(--ink-soft);max-width:48em}

/* Screenshots framed in real Apple device artwork — iPhone 17 Pro Max
   Deep Blue + iPad Pro 13" (M5) Space Black. iPad left, iPhone right,
   equal visible height, together spanning the content width (Corey,
   2027-01-01). Column fr values = each device's width per unit of visible
   height (iPad 1.30435/0.977826, iPhone 0.49/0.986333).

   Measurements (pixel-exact, derived from the PNGs' alpha channel):
     iPhone PNG 1470x3000  visible device 98.6333% of image height
       screen rect:  left 5.1020% top 2.2000% width 89.7959% height 95.6000%
     iPad PNG 3000x2300  visible device 97.7826% of image height
       screen rect:  left 4.1333% top 5.1304% width 91.7333% height 89.7391%
*/
.shots{display:grid;grid-template-columns:1.33393fr 0.49679fr;gap:clamp(12px,3vw,40px);
  align-items:end;width:100%;margin:8px 0 0}
.shot{display:flex;flex-direction:column;align-items:center;gap:12px;min-width:0}
.shot .device{position:relative;width:100%}
.shot .device .screenshot{position:absolute;display:block;object-fit:cover;object-position:center top;background:var(--cream)}
.shot .device .bezel{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;display:block}
.shot.iphone .device{aspect-ratio:1470/3000}
.shot.ipad .device{aspect-ratio:3000/2300}
.shot .caption{font-size:.72em;font-weight:700;text-transform:uppercase;letter-spacing:2px;color:var(--muted)}
.shot a.zoom{position:absolute;display:block;cursor:zoom-in;overflow:hidden}
.shot.iphone a.zoom{left:5.1020%;top:2.2000%;width:89.7959%;height:95.6000%;border-radius:11%/5.2%}
.shot.ipad a.zoom{left:4.1333%;top:5.1304%;width:91.7333%;height:89.7391%;border-radius:2.4%/3.2%}
.shot a.zoom .screenshot{position:static;width:100%;height:100%;border-radius:0}
.shot a.zoom:focus-visible{outline:2px solid var(--terracotta);outline-offset:2px}

.lb{position:fixed;inset:0;background:rgba(30,20,12,.88);display:none;
  align-items:center;justify-content:center;z-index:9999;padding:24px;cursor:zoom-out}
.lb.open{display:flex}
.lb img{max-width:100%;max-height:100%;width:auto;height:auto;border-radius:4px;
  box-shadow:0 20px 60px rgba(0,0,0,.5);object-fit:contain}
.lb-close{position:fixed;top:16px;right:20px;background:none;border:0;color:var(--cream);
  font-size:2em;line-height:1;cursor:pointer;padding:6px 12px;font-family:var(--sans)}

.video{max-width:900px;margin:0 auto;border-radius:8px;overflow:hidden;border:1px solid var(--line);background:var(--ink)}
.video iframe{display:block;width:100%;aspect-ratio:16/9;border:0}

.glance{max-width:1240px;margin:0 auto;padding:28px 24px 0;display:grid;grid-template-columns:repeat(var(--tiles,6),1fr);gap:10px}
.tile{background:var(--cream);border:1px solid var(--line);border-radius:6px;padding:14px 14px 12px;text-decoration:none;
  display:flex;flex-direction:column;gap:2px;transition:border-color .15s}
.tile:hover{border-color:var(--gold)}
.tile .k{font-size:.64em;font-weight:700;text-transform:uppercase;letter-spacing:2px;color:var(--muted)}
.tile .v{font-family:var(--serif);font-size:1.55em;font-weight:700;line-height:1.15}
.tile .s{font-size:.76em;color:var(--ink-soft);line-height:1.35}
.version{max-width:1240px;margin:18px auto 0;padding:0 40px;text-align:center;color:var(--ink-soft)}
.version a{color:var(--terracotta);font-weight:600}

.secbar{position:sticky;top:0;z-index:40;background:rgba(232,223,200,.94);-webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px);
  border-bottom:1px solid var(--line);margin-top:28px}
.secbar div{max-width:1240px;margin:0 auto;padding:0 24px;display:flex;gap:2px;overflow-x:auto}
.secbar a{padding:12px 12px 10px;font-size:.82em;text-decoration:none;color:var(--ink-soft);white-space:nowrap;border-bottom:2px solid transparent}
.secbar a.on{color:var(--ink);border-bottom-color:var(--terracotta)}

.layout{max-width:1240px;margin:0 auto;padding:0 24px}
main{min-width:0;padding-bottom:40px}
.refhead{margin:64px 0 0;padding:22px 0 0;border-top:2px solid var(--ink)}
.refhead .k{font-size:.7em;font-weight:700;text-transform:uppercase;letter-spacing:3px;color:var(--terracotta);margin:0}
.refhead .t{font-family:var(--serif);font-size:2em;font-weight:700;margin:4px 0 6px;color:var(--ink)}
.refhead .s{margin:0}

.machines{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.machine{background:var(--cream);border:1px solid var(--line);border-radius:6px}
.machine summary{list-style:none;cursor:pointer;padding:12px 14px;display:flex;flex-direction:column}
.machine summary::-webkit-details-marker{display:none}
.machine[open]{grid-column:1/-1}
.mname{font-family:var(--serif);font-size:1.15em;font-weight:700}
.mmeta{font-size:.74em;color:var(--muted);font-variant-numeric:tabular-nums}
.machine ul,.globals ul{list-style:none;margin:0;padding:4px 14px 14px;display:grid;grid-template-columns:repeat(3,1fr);gap:2px 24px}
.machine li,.globals li{display:flex;justify-content:space-between;gap:10px;font-size:.9em;color:var(--ink-soft);padding:4px 0;border-bottom:1px dotted var(--line)}
.n{color:var(--muted);font-family:var(--mono);font-size:.86em;white-space:nowrap}
.globals{margin-top:12px;background:var(--paper);border:1px solid var(--line);border-radius:6px}
.globals h3{font-size:.68em;font-weight:700;text-transform:uppercase;letter-spacing:2px;color:var(--muted);margin:0;padding:12px 14px 4px}

.pb{background:var(--cream);border:1px solid var(--line);border-radius:6px;padding:20px 24px;text-align:left}
.pb h3{font-family:var(--serif);font-size:1.15em;margin:0 0 6px}
.pb p{margin:0 0 12px;color:var(--ink-soft)}
.mlist{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:6px 24px}
.mlist li{display:flex;justify-content:space-between;gap:12px;color:var(--ink-soft);padding:4px 0;border-bottom:1px dotted var(--line)}
.globals-line{margin-top:14px !important;text-align:center;font-size:.9em;color:var(--muted) !important}
.globals-line strong{color:var(--ink);font-weight:600}

.chart-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:6px 0 12px}
.chart-tools input{font:inherit;font-size:.9em;padding:8px 12px;border:1px solid var(--line);border-radius:999px;background:var(--paper);min-width:0;flex:1 1 180px;max-width:260px;color:var(--ink)}
.chip{font:inherit;font-size:.78em;font-weight:600;padding:6px 12px;border-radius:999px;border:1px solid var(--line);background:var(--paper);color:var(--ink-soft);cursor:pointer;margin-left:auto}
.ccchart{border:1px solid var(--line);border-radius:6px;background:var(--paper);padding:0 0 4px}
.cchead{display:grid;grid-template-columns:56px 1fr 78px 56px 1fr 78px;background:var(--cream);border-bottom:1px solid var(--line);border-radius:6px 6px 0 0}
.cchead span{font-size:.62em;text-transform:uppercase;letter-spacing:2px;color:var(--muted);padding:10px 12px;font-weight:700}
.cchead span:nth-child(4){border-left:1px solid var(--line)}
table{width:100%;border-collapse:collapse;font-size:.9em}
#cct,#cct tbody{display:block}
#cct tbody{columns:2;column-gap:0;column-rule:1px solid var(--line)}
#cct tr{display:grid;grid-template-columns:56px 1fr 78px;break-inside:avoid;border-bottom:1px dotted var(--line)}
#cct tr.hide{display:none}
#cct td{padding:6px 12px;color:var(--ink-soft);vertical-align:top}
#cct td.cc{font-family:var(--mono);color:var(--ink);font-weight:600;white-space:nowrap}
#cct td.rng{font-family:var(--mono);white-space:nowrap}
#cct td.notes{grid-column:2/-1;padding-top:0;font-size:.8em;color:var(--muted)}
#cct td.notes:empty{display:none}
.tablewrap{border:1px solid var(--line);border-radius:6px;overflow:auto;background:var(--paper);max-width:640px;margin-top:14px}
.tablewrap th{text-align:left;font-size:.68em;text-transform:uppercase;letter-spacing:2px;color:var(--muted);padding:10px 12px;border-bottom:1px solid var(--line);background:var(--cream)}
.tablewrap td{padding:7px 12px;border-bottom:1px dotted var(--line);color:var(--ink-soft);vertical-align:top}
.tablewrap td.cc{font-family:var(--mono);color:var(--ink);font-weight:600;white-space:nowrap}

.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.card{background:var(--cream);border:1px solid var(--line);border-radius:6px;padding:16px 18px}
.card h3{font-size:.68em;font-weight:700;text-transform:uppercase;letter-spacing:2px;color:var(--muted);margin:0 0 6px}
.card p{margin:0;font-size:.95em}
.card a.more{display:inline-block;margin-top:10px;font-size:.84em;font-weight:600;color:var(--terracotta);text-decoration:none}
.manual-text{margin-top:14px} .manual-text a{color:var(--terracotta);font-weight:600;text-decoration:none}

.q{border-bottom:1px solid var(--line)}
.q summary{cursor:pointer;list-style:none;padding:14px 28px 14px 0;font-family:var(--serif);font-size:1.12em;font-weight:700;position:relative}
.q summary::-webkit-details-marker{display:none}
.q summary::after{content:"+";position:absolute;right:4px;top:12px;color:var(--gold);font-family:var(--sans);font-weight:400;font-size:1.3em}
.q[open] summary::after{content:"\2013"}
.q p{margin:0 0 16px}

.sources{font-size:.88em}
.sources dl{display:grid;grid-template-columns:180px 1fr;gap:6px 18px;margin:0}
.sources dt{color:var(--muted);font-size:.8em;font-weight:700;text-transform:uppercase;letter-spacing:1.5px;padding-top:2px}
.sources dd{margin:0;color:var(--ink-soft);overflow-wrap:anywhere}

.related{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.related a{background:var(--cream);border:1px solid var(--line);border-radius:6px;padding:12px 14px;text-decoration:none}
.related .t{font-family:var(--serif);font-weight:700;display:block}
.related .d{font-size:.76em;color:var(--muted)}

footer{max-width:1240px;margin:60px auto 0;border-top:1px solid var(--line);padding:24px 24px 64px;font-size:.78em;
  color:var(--muted);display:flex;gap:20px;flex-wrap:wrap;align-items:center;justify-content:center;text-transform:uppercase;letter-spacing:2px}
footer a{text-decoration:none}
footer a:hover{color:var(--ink)}
footer .social{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px}
footer .social svg{width:18px;height:18px;display:block}
.updated{width:100%;text-align:center}

@media(max-width:900px){
  .opening{padding:0 24px} .title-card{padding-top:36px}
  h1{font-size:2.4em}
  .glance{grid-template-columns:repeat(2,minmax(0,1fr))} .tile .v{font-size:1.3em}
  .machines{grid-template-columns:repeat(2,minmax(0,1fr))}
  .machine ul,.globals ul,.mlist{grid-template-columns:minmax(0,1fr)}
  #cct tbody{columns:1} .cchead{grid-template-columns:56px 1fr 78px} .cchead span:nth-child(n+4){display:none}
  .two,.three{grid-template-columns:1fr} .related{grid-template-columns:1fr 1fr}
  .sources dl{grid-template-columns:1fr}
  .chip{margin-left:0}
}
"""

JS = r"""
(function(){
  var lb=document.getElementById('lb'),img=document.getElementById('lb-img');
  document.querySelectorAll('.shot a.zoom').forEach(function(a){
    a.addEventListener('click',function(ev){
      ev.preventDefault();img.src=a.getAttribute('href');img.alt=a.querySelector('img').alt;
      lb.hidden=false;lb.classList.add('open');document.body.style.overflow='hidden';
    });
  });
  function close(){lb.classList.remove('open');lb.hidden=true;img.src='';document.body.style.overflow=''}
  lb.addEventListener('click',close);
  document.addEventListener('keydown',function(ev){if(ev.key==='Escape')close()});
  var q=document.getElementById('ccq');
  if(q){
    var rows=[].slice.call(document.querySelectorAll('#cct tbody tr'));
    q.oninput=function(){var t=q.value.trim().toLowerCase();rows.forEach(function(r){
      r.classList.toggle('hide',!!t&&r.textContent.toLowerCase().indexOf(t)<0)})};
    document.getElementById('csv').onclick=function(){
      var out=['CC,Parameter,Range'],s=this;rows.forEach(function(r){if(r.classList.contains('hide'))return;
        out.push([].map.call(r.cells,function(c){return '"'+c.textContent.replace(/"/g,'""')+'"'}).join(','))});
      navigator.clipboard.writeText(out.join('\n'));s.textContent='Copied';setTimeout(function(){s.textContent='Copy as CSV'},1400)};
  }
  var links=[].slice.call(document.querySelectorAll('.secbar a[href^="#"]'));
  if(links.length&&'IntersectionObserver' in window){
    var io=new IntersectionObserver(function(es){es.forEach(function(en){if(en.isIntersecting){
      links.forEach(function(l){l.classList.toggle('on',l.getAttribute('href')==='#'+en.target.id)})}})},{rootMargin:'0px 0px -70% 0px'});
    document.querySelectorAll('main h2[id]').forEach(function(h){io.observe(h)});
  }
})();
"""

FOOTER_SOCIAL = (
    '<a class="social" href="https://instagram.com/pedaleditor" target="_blank" rel="noopener" aria-label="Instagram"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="3" y="3" width="18" height="18" rx="5" ry="5" fill="none" stroke="currentColor" stroke-width="1.75"/><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="1.75"/><circle cx="17.5" cy="6.5" r="1.15" fill="currentColor"/></svg></a>'
    '<a class="social" href="https://tiktok.com/@pedaleditor" target="_blank" rel="noopener" aria-label="TikTok"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19.5 8.6a6.4 6.4 0 0 1-3.8-1.2v7.4a5.4 5.4 0 1 1-5.4-5.4v3a2.4 2.4 0 1 0 2.4 2.4V2.5h2.9a4.3 4.3 0 0 0 3.9 4z" fill="currentColor"/></svg></a>'
    '<a class="social" href="https://youtube.com/@meaningfulsound" target="_blank" rel="noopener" aria-label="YouTube"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.6 3.6 12 3.6 12 3.6s-7.6 0-9.4.5A3 3 0 0 0 .5 6.2C0 8 0 12 0 12s0 4 .5 5.8a3 3 0 0 0 2.1 2.1c1.8.5 9.4.5 9.4.5s7.6 0 9.4-.5a3 3 0 0 0 2.1-2.1c.5-1.8.5-5.8.5-5.8s0-4-.5-5.8zM9.6 15.6V8.4L15.8 12z" fill="currentColor"/></svg></a>'
)


def cc_label(q):
    return f'CC {q["cc"]}' if q.get("cc") is not None else ""


def render_page(pid, profile, brand_slug, brand_name, display_name, desc, is_audited, videos):
    pedal_slug = site_data.pedal_slug(pid)
    name_plain = strip_html(display_name)
    full = f"{brand_name} {name_plain}"
    canon = f"{SITE}/{brand_slug}/{pedal_slug}/"
    brand_short = "Walrus" if brand_slug == "walrus-audio" else brand_name
    mac = site_data.mac_name()
    today_h = datetime.date.today().strftime("%-d %B %Y")

    rows, n_controls = machine_rows(profile)
    cats = profile.get("effectCategories", [])
    glob = profile.get("globalParameters", [])
    cfg = profile.get("midiConfig") or {}
    mr = profile.get("midiReference") or {}
    ccs = sorted((c for c in mr.get("controlChanges", []) if c.get("cc") is not None), key=lambda c: c["cc"])
    pcs = mr.get("programChanges", [])
    tempo = profile.get("tempoCapability") or {}
    ttype = tempo.get("type")
    clock = ttype in ("clockOrTap", "clockOnly")
    tap_cc = tempo.get("tapCC")
    clock_cc = tempo.get("clockEnableCC")
    slots = profile.get("hardwareSlots") or 0
    chan = profile.get("midiChannel")
    saves = cfg.get("saveMethod") == "program_change"
    # Profile prose (manualSaveInstructions, midiReference descriptions, PC notes)
    # is written for the app and the audit, not the public: it carries markdown,
    # decision IDs and source disagreements. Pages print structured facts only.
    select_cc = cats[0].get("selectCC") if cats else None
    bypass = next((g for g in glob if g.get("name", "").lower() == "bypass" and g.get("cc") is not None), None)
    manual = profile.get("manualURL")
    preset_browser = is_preset_browser_profile(profile)
    n_machines = len(rows)

    # ---------- opening + devices ----------
    shots = ""
    for kind, bezel in (("ipad", "ipad-pro-13-space-black-landscape.png"), ("iphone", "iphone-17-pm-deep-blue.png")):
        rel = find_shot(pedal_slug, kind)
        label = "iPad" if kind == "ipad" else "iPhone"
        inner = (f'<a class="zoom" href="../../{rel}" aria-label="Open full-size {label} screenshot">'
                 f'<img class="screenshot" src="../../{rel}" alt="{e(full)} on {label} in PedalEditor"></a>') if rel else ""
        shots += (f'<div class="shot {kind}"><div class="device">{inner}'
                  f'<img class="bezel" src="../../images/devices/{bezel}" alt=""></div>'
                  f'<p class="caption">{label}</p></div>')
    second_pill = ('<a class="pill" href="#reference">MIDI reference</a>' if is_audited and ccs
                   else f'<a class="pill" href="../">All {e(brand_short)}</a>')
    opening = f"""<div class="opening">
<header class="title-card">
  <h1><span class="brand">{e(brand_name)}</span>{display_name}</h1>
  <p class="lede">{desc}</p>
  <div class="links"><a class="pill filled" href="{APP_STORE}">App Store</a>{second_pill}</div>
</header>
<h2>In the app</h2>
<div class="shots">{shots}</div>
</div>"""

    vid = videos.get(pid)
    video_html = (f'<div class="opening"><h2>Watch</h2><div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{vid}" '
                  f'title="{e(full)} in PedalEditor" allowfullscreen loading="lazy"></iframe></div></div>') if vid else ""

    # ---------- what the app does ----------
    glance = [("Wireless control", "iPhone, iPad, Mac", "over Bluetooth, Wi‑Fi or USB", "#connect" if is_audited else "")]
    glance.append(("Presets", "Infinite",
                   f"in the app · save any to the pedal's {slots} slots" if slots and saves else "in the app",
                   "#presets" if is_audited else ""))
    if n_machines > 1:
        glance.append(("Machines", str(n_machines), "each one a card, its controls on one screen", "#machines" if is_audited else ""))
    glance.append(("Controls", str(n_controls), "the knobs and every parameter behind them", "#machines" if is_audited else ""))
    if pid in VERIFIED_CAPTURE and slots:
        glance.append(("Capture", "Presets in", f"pull the {slots} on the pedal into the app", "#presets"))
    if clock:
        glance.append(("Tempo", "MIDI clock", "the app sends clock" + ("; tap from the screen" if tap_cc is not None else ""), "#tempo" if is_audited else ""))
    elif tap_cc is not None:
        glance.append(("Tempo", "Tap", "tap tempo from the screen", "#tempo" if is_audited else ""))
    glance_html = "".join(
        (f'<a class="tile" href="{h}">' if h else '<div class="tile">')
        + f'<span class="k">{e(k)}</span><span class="v">{e(v)}</span><span class="s">{e(s)}</span>'
        + ("</a>" if h else "</div>") for k, v, s, h in glance)
    glance_html = f'<section class="glance" style="--tiles:{len(glance)}" aria-label="What the app does">{glance_html}</section>'

    version_note = ""
    if f"{pid}-mx" in site_data.AVAILABLE:
        mx = site_data.row(f"{pid}-mx")
        version_note = (f'<p class="version">This page covers the original {e(name_plain)}. Looking for the '
                        f'<a href="../{mx["pedalSlug"]}/">{e(mx["name"])}</a>?</p>')

    # ---------- FAQ ----------
    faq = [(f"Is there an app for the {full}?",
            f"Yes. PedalEditor controls the {name_plain} from iPhone, iPad or an {mac} over Bluetooth MIDI, "
            f"Wi-Fi or USB. Every machine and every parameter behind the front panel is on one screen.")]
    if chan is not None:
        faq.append((f"What MIDI channel does the {name_plain} use?",
                    f"Channel {chan} by default. PedalEditor sends on whichever channel you set for it in the app."))
    if ccs:
        knobs = [c for c in ccs if (c.get("category") or "").lower() in ("knob", "knobs")]
        a = f"The {name_plain} answers to {len(ccs)} Control Change numbers."
        if knobs:
            a += " The front-panel knobs: " + ", ".join(f"{c['name']} CC {c['cc']}" for c in knobs) + "."
        extra = []
        if select_cc is not None and n_machines > 1:
            extra.append(f"Machine select is CC {select_cc}")
        if bypass:
            extra.append(f"bypass is CC {bypass['cc']}")
        if extra:
            s = " and ".join(extra) + "."
            a += " " + s[0].upper() + s[1:]
        a += " The full chart is on this page."
        faq.append((f"What MIDI CC numbers does the {name_plain} use?", a))
    if slots:
        a = f"The pedal holds {slots}."
        if saves:
            a += f" PedalEditor's library holds infinite presets, and saves any of them to any of the {slots} slots."
        faq.append((f"How many presets does the {name_plain} hold?", a))
    if clock:
        a = "Yes. PedalEditor sends MIDI clock."
        if clock_cc is not None:
            a += f" Turn clock following on with CC {clock_cc}."
        if tap_cc is not None:
            a += f" Tap tempo is CC {tap_cc}."
        faq.append((f"Does the {name_plain} sync to MIDI clock?", a))
    if manual:
        faq.append((f"Where is the {name_plain} manual?",
                    f"{brand_name} publishes it on its own website, and this page links to it." + (" The MIDI chart here is built from it." if ccs else "")))

    # ---------- structured data ----------
    ld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "PedalEditor", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": brand_name, "item": f"{SITE}/{brand_slug}/"},
            {"@type": "ListItem", "position": 3, "name": name_plain, "item": canon}]},
        {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "PedalEditor",
         "applicationCategory": "MusicApplication", "operatingSystem": f"iOS, iPadOS, macOS ({mac})",
         "url": APP_STORE},
        {"@context": "https://schema.org", "@type": "WebPage", "name": f"{full} in PedalEditor", "url": canon,
         "dateModified": datetime.date.today().isoformat(),
         "about": {"@type": "Product", "name": full, "brand": {"@type": "Brand", "name": brand_name}}},
    ]
    if is_audited:
        ld.insert(0, {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    if vid:
        ld.append({"@context": "https://schema.org", "@type": "VideoObject", "name": f"{full} in PedalEditor",
                   "description": f"The {full} controlled wirelessly from PedalEditor.",
                   "thumbnailUrl": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                   "embedUrl": f"https://www.youtube.com/embed/{vid}",
                   "contentUrl": f"https://www.youtube.com/watch?v={vid}"})
    ld_html = "\n".join(f'<script type="application/ld+json">\n{json.dumps(x, indent=1, ensure_ascii=False)}\n</script>' for x in ld)

    if is_audited and ccs:
        title = f"{full} App and MIDI CC Chart | PedalEditor"
    else:
        title = f"{full} App | PedalEditor"
    meta_desc = (f"Control the {full} wirelessly from iPhone, iPad or {mac} with PedalEditor: "
                 + (f"{n_machines} machines, " if n_machines > 1 else "") + f"{n_controls} controls, infinite presets."
                 + (f" Plus all {len(ccs)} MIDI CCs, channel, clock and saving." if is_audited and ccs else ""))
    ipad_rel = find_shot(pedal_slug, "ipad")
    og_img = f"{SITE}/{ipad_rel}" if ipad_rel else f"{SITE}/images/banner.jpg"

    # ---------- reference (available pedals only) ----------
    # The CC chart prints number, name and range only. midiReference
    # descriptions are audit notes on some profiles (decision IDs, source
    # disagreements) and were never written for the public.
    if is_audited:
        sections = []
        body = []
        if preset_browser:
            sections.append(("machines", "Presets" if not cats else "What's inside"))
            body.append(f'<h2 id="machines">What&rsquo;s inside</h2>{preset_browser_block(profile, len(glob))}')
        else:
            cards = []
            for c in cats:
                algs = c.get("algorithms", [])
                for a in algs:
                    ps = a.get("parameters", [])
                    lis = "".join(f'<li><span>{e(q["name"])}</span><span class="n">{cc_label(q)}</span></li>' for q in ps)
                    sel = ""
                    if c.get("selectCC") is not None and len(algs) == 1 and c.get("value") is not None:
                        sel = f' · CC {c["selectCC"]} = {c["value"]}'
                    cards.append(f'<details class="machine"><summary><span class="mname">{e(a.get("name", c.get("name", "")))}</span>'
                                 f'<span class="mmeta">{len(ps)} control{"s" if len(ps) != 1 else ""}{e(sel)}</span></summary>'
                                 + (f'<ul>{lis}</ul>' if lis else "") + '</details>')
            glob_lis = "".join(f'<li><span>{e(g["name"])}</span><span class="n">{cc_label(g)}</span></li>' for g in glob)
            if n_machines > 1:
                sub = f"{n_machines} machines" + (f", selected on CC {select_cc}." if select_cc is not None else ".")
            else:
                sub = f"{n_controls} controls."
            sections.append(("machines", "Machines" if n_machines > 1 else "Controls"))
            body.append(f'<h2 id="machines">{"Machines" if n_machines > 1 else "Controls"}</h2><p class="h2sub">{e(sub)}</p>'
                        + ('<p>Open a machine to see its controls and the CC each one answers to.</p>' if n_machines > 1 else "")
                        + f'<div class="machines">{"".join(cards)}</div>'
                        + (f'<div class="globals"><h3>Global controls · {len(glob)}</h3><ul>{glob_lis}</ul></div>' if glob else ""))
        if ccs:
            cc_rows = "".join(f'<tr><td class="cc">{c["cc"]}</td><td>{e(c.get("name", ""))}</td>'
                              f'<td class="rng">{e(str(c.get("range") or ""))}</td></tr>'
                              for c in ccs)
            sections.append(("midi", "MIDI CC chart"))
            body.append(f"""<h2 id="midi">MIDI CC chart</h2>
<p class="h2sub">{len(ccs)} Control Change numbers.</p>
<p>The map PedalEditor sends, built from {e(brand_name)}'s manual and checked control by control.</p>
<div class="chart-tools"><input id="ccq" type="search" placeholder="Filter by name or number" aria-label="Filter the CC chart">
<button class="chip" id="csv" type="button">Copy as CSV</button></div>
<div class="ccchart"><div class="cchead"><span>CC</span><span>Parameter</span><span>Range</span><span>CC</span><span>Parameter</span><span>Range</span></div>
<table id="cct"><tbody>{cc_rows}</tbody></table></div>""")
        if slots:
            sub = "Infinite in the app." + (f" {slots} on the pedal" + (", recalled by Program Change." if pcs else ".") if slots else "")
            app_card = "Presets live in the app library. Save what you want to the pedal from any preset, in any order."
            if pid in VERIFIED_CAPTURE:
                app_card += f" The {name_plain} can also send what's on it back to the app, so you can capture the presets already there."
            sections.append(("presets", "Presets &amp; saving"))
            body.append(f'<h2 id="presets">Presets &amp; saving</h2><p class="h2sub">{e(sub)}</p>'
                        f'<div class="two" style="margin-top:16px"><div class="card"><h3>From PedalEditor</h3><p>{e(app_card)}</p></div>'
                        + '</div>')
        if clock or tap_cc is not None:
            tcards = []
            if clock:
                tcards.append('<div class="card"><h3>MIDI clock</h3><p>'
                              + (f"Turn clock following on with CC {clock_cc}. " if clock_cc is not None else "")
                              + 'PedalEditor sends MIDI clock from its tempo.</p></div>')
            if tap_cc is not None:
                tcards.append(f'<div class="card"><h3>Tap</h3><p>Tap tempo on CC {tap_cc}.</p></div>')
            sections.append(("tempo", "Tempo"))
            body.append(f'<h2 id="tempo">Tempo</h2><p class="h2sub">{"MIDI clock or tap" if clock and tap_cc is not None else ("MIDI clock" if clock else "Tap tempo")}.</p>'
                        f'<div class="two">{"".join(tcards)}</div>')
        sections.append(("connect", "Connecting"))
        body.append("""<h2 id="connect">Connecting</h2>
<p class="h2sub">Bluetooth leads. Wi&#8209;Fi and USB work too.</p>
<div class="three">
<div class="card"><h3>Bluetooth</h3><p>A Bluetooth LE MIDI adapter on the pedal's MIDI input. Pair inside the app on iPhone and iPad; on Mac you pair in Audio MIDI Setup.</p><a class="more" href="../../guides/connecting/">Connecting guide &rarr;</a></div>
<div class="card"><h3>Wi&#8209;Fi</h3><p>An RTP-MIDI network session, through any network MIDI interface.</p><a class="more" href="../../guides/connecting/">Connecting guide &rarr;</a></div>
<div class="card"><h3>USB</h3><p>Any class-compliant Core MIDI interface.</p><a class="more" href="../../guides/connecting/">Connecting guide &rarr;</a></div>
</div>""" + (f'<p class="manual-text"><a href="{e(manual)}">{e(full)} manual &rarr;</a></p>' if manual else ""))
        sections.append(("faq", "FAQ"))
        body.append(f'<h2 id="faq">FAQ</h2><p class="h2sub">What people ask about the {e(name_plain)}.</p>'
                    + "".join(f'<details class="q"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq))
        sections.append(("sources", "Sources"))
        body.append('<h2 id="sources">Sources</h2><div class="sources"><dl>'
                    + (f'<dt>Manual</dt><dd><a href="{e(manual)}">{e(full)} manual</a></dd>' if manual else "")
                    + f'<dt>Profile</dt><dd>{e(pid)} v{e(str(profile.get("version", "")))}, as shipped in PedalEditor {e(str(site_data.VERSION))}</dd>'
                    + f'<dt>Checked</dt><dd>Built from the {e(full)} user manual and audited before it shipped.</dd>'
                    + f'<dt>Updated</dt><dd>{today_h}</dd></dl></div>')
        sibs = [r for r in site_data.by_brand().get(brand_name, []) if r["id"] != pid][:4]
        rel_links = "".join(f'<a href="../{r["pedalSlug"]}/"><span class="t">{e(r["name"])}</span><span class="d">{e(brand_name)}</span></a>' for r in sibs)
        rel_links += '<a href="../../guides/connecting/"><span class="t">Connecting a pedal</span><span class="d">Guide</span></a>'
        rel_links += f'<a href="../"><span class="t">All {e(brand_short)} pedals</span><span class="d">Brand</span></a>'
        sections.append(("related", "Related"))
        body.append(f'<h2 id="related">Related</h2><div class="related">{rel_links}</div>')

        secbar = '<nav class="secbar" aria-label="On this page"><div>' + "".join(f'<a href="#{i}">{t}</a>' for i, t in sections) + '</div></nav>'
        reference = (f'{secbar}<div class="layout"><main>'
                     f'<div class="refhead" id="reference"><p class="k">Reference</p><p class="t">{e(full)} MIDI</p>'
                     f'<p class="s">Every fact below is what PedalEditor sends, checked against {e(brand_name)}\'s manual.</p></div>'
                     + "\n".join(body) + '</main></div>')
    else:
        inside = preset_browser_block(profile, len(glob)) if preset_browser else simple_machine_list(rows, n_controls, len(glob), display_name)
        reference = (f'<div class="layout"><main><h2>What&rsquo;s inside</h2>{inside}'
                     f'<h2>Facts</h2><p>{site_data.platform_sentence()} Connects over Bluetooth LE MIDI, Wi&#8209;Fi (RTP&#8209;MIDI) or USB.</p>'
                     f'<p>Built from the {e(full)} user manual and releasing soon. <a href="../">The rest of the {e(brand_short)} line is here.</a></p>'
                     '</main></div>')

    return pedal_slug, f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)}</title>
<meta name="description" content="{e(meta_desc)}">
<meta name="author" content="Meaningful Sound">
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
<meta name="theme-color" content="#e8dfc8">
<link rel="canonical" href="{canon}">
<link rel="alternate" type="text/markdown" title="LLM-friendly summary" href="/llms.txt">
<meta name="apple-itunes-app" content="app-id=6761016084, app-argument={canon}">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Meaningful Sound">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(meta_desc)}">
<meta property="og:url" content="{canon}">
<meta property="og:image" content="{og_img}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(meta_desc)}">
<meta name="twitter:image" content="{og_img}">
{ld_html}
<style>{CSS}</style>
</head>
<body>
<div class="banner"><img src="../../images/banner.jpg" width="1211" height="471" alt="The PedalEditor app icon floating above a desert at dusk"></div>
{opening}
{video_html}
{glance_html}
{version_note}
{reference}
<footer>
<a href="../../">PedalEditor</a><a href="/">Meaningful Sound</a><a href="../">{e(brand_short)}</a><a href="../../guides/">Guides</a><a href="../../reference/">Reference</a><a href="../../privacy/">Privacy</a>
{FOOTER_SOCIAL}
<span class="updated">Updated {today_h}</span>
</footer>
<div class="lb" id="lb" role="dialog" aria-modal="true" aria-label="Screenshot preview" hidden>
<button class="lb-close" type="button" aria-label="Close preview">&times;</button><img id="lb-img" alt="">
</div>
<script>{JS}</script>
</body>
</html>
"""


def main():
    copy = load_brand_copy()
    videos = load_videos()
    written = 0
    for pid in sorted(copy):
        _prefix, brand_slug, brand_name = site_data.brand(pid)
        display_name, desc, is_audited = copy[pid]
        profile = load_profile(pid)
        pedal_slug, html_out = render_page(pid, profile, brand_slug, brand_name, display_name, desc, is_audited, videos)
        out_dir = os.path.join(OUT_ROOT, brand_slug, pedal_slug)
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "index.html"), "w") as fh:
            fh.write(html_out)
        written += 1
    print(f"{written} pedal pages written "
          f"({sum(1 for v in copy.values() if v[2])} available, "
          f"{sum(1 for v in copy.values() if not v[2])} releasing).")


if __name__ == "__main__":
    main()
