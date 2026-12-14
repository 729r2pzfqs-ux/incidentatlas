#!/usr/bin/env python3
"""IncidentAtlas.org static site generator.

Reads data/nps-mortality.csv (NPS mortality data, one row per death) and
data/places.yaml (hand-written place and incident pages), copies static/
and writes the finished site to docs/ (GitHub Pages serves /docs on main).

    python3 generate.py

Build-time rules (the build fails if any is broken):
  * every page has a unique meta description of 120-160 characters
  * every page title is unique
  * every internal link points at a page that exists
  * no em dashes
"""
import csv
import datetime
import html
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote_plus

import yaml

sys.path.insert(0, str(Path(__file__).parent / "scripts"))
from park_states import DISPLAY, STATES as PARK_STATES  # noqa: E402

ROOT = Path(__file__).parent
DATA = ROOT / "data"
STATIC = ROOT / "static"
OUT = ROOT / "docs"

SITE = "https://incidentatlas.org"
SITE_NAME = "Incident Atlas"
DOMAIN = "incidentatlas.org"
EMAIL = "info@incidentatlas.org"
CSS_V = "1"
TITLE_MAX = 60      # Ahrefs flags longer titles
BRAND_SUFFIX = " | Incident Atlas"
TITLES_LEN = {}

GA_ID = "G-N4TYMK2S0R"
AHREFS_KEY = "hxQr4FGQTuesGz5rJsT+WA"
CONSENT_DENIED_REGIONS = [
    "BE", "BG", "CZ", "DK", "DE", "EE", "IE", "GR", "ES", "FR", "HR", "IT", "CY",
    "LV", "LT", "LU", "HU", "MT", "NL", "AT", "PL", "PT", "RO", "SI", "SK", "FI",
    "SE", "GB", "CH", "IS", "LI", "NO",
]

TODAY = datetime.date.today()
UPDATED = TODAY.strftime("%-d %B %Y")

NPS_SOURCE = "https://home.nps.gov/aboutus/mortality-data.htm"
DATA_LICENSE = "https://creativecommons.org/licenses/by/4.0/"
NPS_THROUGH = "February 2026"
MIN_INDEX = 5          # NPS park pages with fewer deaths are noindex
CRISIS = ('<p class="crisis"><strong>If you are struggling,</strong> help is available. In the US, call or text '
          '<a href="tel:988">988</a> to reach the Suicide and Crisis Lifeline. Elsewhere, contact your local emergency '
          'number or a crisis line in your country.</p>')

PAGES, DESCS, NOINDEX = {}, {}, set()


def esc(s):
    return html.escape(str(s), quote=True)


def slugify(s):
    s = s.lower().replace("&", "and").replace("'", "").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def n(x):
    return f"{x:,}"


def plural(k, one, many=None):
    return f"{n(k)} {one if k == 1 else (many or one + 's')}"


# --------------------------------------------------------------------------
# Geography
# --------------------------------------------------------------------------

STATE_NAMES = {
    'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
    'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'DC': 'District of Columbia',
    'FL': 'Florida', 'GA': 'Georgia', 'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois',
    'IN': 'Indiana', 'IA': 'Iowa', 'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana',
    'ME': 'Maine', 'MD': 'Maryland', 'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota',
    'MS': 'Mississippi', 'MO': 'Missouri', 'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada',
    'NH': 'New Hampshire', 'NJ': 'New Jersey', 'NM': 'New Mexico', 'NY': 'New York',
    'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio', 'OK': 'Oklahoma', 'OR': 'Oregon',
    'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina', 'SD': 'South Dakota',
    'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont', 'VA': 'Virginia',
    'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
    'PR': 'Puerto Rico', 'VI': 'US Virgin Islands', 'GU': 'Guam', 'MP': 'Northern Mariana Islands',
}
TERRITORIES = ['PR', 'VI', 'GU', 'MP']

# NPR-style tile grid (column, row), same layout as coldcaseindex.com
TILE_GRID = {
    'AK': (0, 0), 'ME': (11, 0),
    'WI': (6, 1), 'VT': (10, 1), 'NH': (11, 1),
    'WA': (1, 2), 'ID': (2, 2), 'MT': (3, 2), 'ND': (4, 2), 'MN': (5, 2), 'IL': (6, 2),
    'MI': (7, 2), 'NY': (9, 2), 'MA': (10, 2),
    'OR': (1, 3), 'NV': (2, 3), 'WY': (3, 3), 'SD': (4, 3), 'IA': (5, 3), 'IN': (6, 3),
    'OH': (7, 3), 'PA': (8, 3), 'NJ': (9, 3), 'CT': (10, 3), 'RI': (11, 3),
    'CA': (1, 4), 'UT': (2, 4), 'CO': (3, 4), 'NE': (4, 4), 'MO': (5, 4), 'KY': (6, 4),
    'WV': (7, 4), 'VA': (8, 4), 'MD': (9, 4), 'DE': (10, 4),
    'AZ': (2, 5), 'NM': (3, 5), 'KS': (4, 5), 'AR': (5, 5), 'TN': (6, 5), 'NC': (7, 5),
    'SC': (8, 5), 'DC': (9, 5),
    'OK': (4, 6), 'LA': (5, 6), 'MS': (6, 6), 'AL': (7, 6), 'GA': (8, 6),
    'HI': (0, 7), 'TX': (4, 7), 'FL': (9, 7),
}
RAMP = ['#D7E6E0', '#A9CBBE', '#6FA592', '#3F7E6B', '#235247']
RAMP_INK = ['dark', 'dark', 'dark', 'light', 'light']


def state_url(ab):
    return f"/united-states/{slugify(STATE_NAMES[ab])}/"


def tile_map(fills=None, links=None, tips=None, highlight=None):
    T, G = 44, 4
    W, H = 12 * (T + G) - G, 8 * (T + G) - G
    out = []
    for ab, (cx, cy) in sorted(TILE_GRID.items(), key=lambda kv: (kv[1][1], kv[1][0])):
        x, y = cx * (T + G), cy * (T + G)
        on = ab == highlight
        style, lab = "", "map-label"
        if fills and ab in fills:
            style = f' style="fill:{fills[ab][0]}"'
            lab += " map-label-dark" if fills[ab][1] == "dark" else " map-label-light"
        if on:
            lab += " map-label-on"
        tip = (tips or {}).get(ab, STATE_NAMES[ab])
        tile = (f'<rect class="map-tile{" map-tile-on" if on else ""}" x="{x}" y="{y}" width="{T}" '
                f'height="{T}" rx="5"{style}><title>{esc(tip)}</title></rect>'
                f'<text class="{lab}" x="{x + T / 2}" y="{y + T / 2 + 5.5}">{ab}</text>')
        href = (links or {}).get(ab)
        out.append(f'<a href="{href}" aria-label="{esc(tip)}">{tile}</a>' if href else f"<g>{tile}</g>")
    return (f'<svg class="tilemap" viewBox="0 0 {W} {H}" role="img" aria-label="Map of US states" '
            f'xmlns="http://www.w3.org/2000/svg">{"".join(out)}</svg>')


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

ROWS = list(csv.DictReader((DATA / "nps-mortality.csv").open(encoding="utf-8")))
P = yaml.safe_load((DATA / "places.yaml").read_text(encoding="utf-8"))
COUNTRIES = P["countries"]
PLACES = P["places"]
BY_ID = {p["id"]: p for p in PLACES}
CHECKED = P["checked"].strftime("%-d %B %Y")

BY_PARK = defaultdict(list)
for r in ROWS:
    BY_PARK[r["park"]].append(r)


class Park:
    def __init__(self, name):
        self.name = name
        self.display = DISPLAY.get(name, name)
        self.states = PARK_STATES[name]
        self.state = self.states[0]
        self.rows = BY_PARK[name]
        self.total = len(self.rows)
        self.slug = slugify(self.display)
        if self.state in TERRITORIES:
            self.url = f"/united-states/{slugify(STATE_NAMES[self.state])}/{self.slug}/"
        else:
            self.url = state_url(self.state) + self.slug + "/"
        self.extra = next((p for p in PLACES if p["kind"] == "nps" and p["nps"] == name), None)
        self.indexed = self.total >= MIN_INDEX or self.extra is not None
        self.children = []

    @property
    def short(self):
        return re.sub(r" (National Park|National Recreation Area|National Seashore|National Lakeshore)( & Preserve| and Preserve)?$", "", self.display)


ABBREV = [("National Historical Park", "NHP"), ("National Military Park", "NMP"),
          ("National Historic Site", "NHS"), ("International Historic Site", "IHS"),
          ("National River and Recreation Area", "NRRA"), ("and Preserve", "& Preserve"),
          ("National Battlefield Park", "NBP"), ("National Scenic Trail", "NST")]


def abbrev(name):
    for a, b in ABBREV:
        name = name.replace(a, b)
    return name


PARKS = {name: Park(name) for name in sorted(BY_PARK)}
PARK_BY_SLUG_STATE = {}
for pk in PARKS.values():
    key = pk.url
    if key in PARK_BY_SLUG_STATE:
        sys.exit(f"duplicate park url {key}")
    PARK_BY_SLUG_STATE[key] = pk

for p in PLACES:
    if p["kind"] == "nps":
        continue
    if p.get("parent_nps"):
        PARKS[p["parent_nps"]].children.append(p)
    if p.get("parent"):
        BY_ID[p["parent"]].setdefault("_children", []).append(p)


def place_url(p):
    if p["kind"] == "nps":
        return PARKS[p["nps"]].url
    return p["path"]


def region_of(p):
    """(country slug, region label or None, region url or None)."""
    c = p["country"]
    reg = p.get("region")
    if c == "united-states":
        return c, STATE_NAMES[reg], state_url(reg)
    if reg:
        return c, reg, f"/{c}/{slugify(reg)}/"
    return c, None, None


# --------------------------------------------------------------------------
# Page shell
# --------------------------------------------------------------------------

LOGO = (
    '<svg viewBox="0 0 64 64" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="4">'
    '<path d="M8 40c6-14 16-24 28-26 10-2 20 4 22 14 2 12-8 24-24 26C20 56 6 52 8 40z"/>'
    '<path d="M18 39c4-9 11-15 18-16 7-1 12 3 13 8 1 8-6 14-15 15-9 1-18-1-16-7z"/>'
    '</g><circle cx="34" cy="36" r="5" fill="#E6B57A"/></svg>'
)
FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#1F3A44"/>'
    '<g fill="none" stroke="#9FD1BF" stroke-width="4"><path d="M8 40c6-14 16-24 28-26 10-2 20 4 22 14 2 12-8 24-24 26C20 56 6 52 8 40z"/>'
    '<path d="M18 39c4-9 11-15 18-16 7-1 12 3 13 8 1 8-6 14-15 15-9 1-18-1-16-7z"/></g>'
    '<circle cx="34" cy="36" r="5" fill="#E6B57A"/></svg>'
)

NAV = [
    ("/united-states/", "United States"),
    ("/national-parks/", "National parks"),
    ("/incidents/", "Major incidents"),
    ("/world/", "World"),
    ("/about-the-data/", "About the data"),
]


def ldjson(obj):
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>\n")


def head(title, desc, path, ld=None, noindex=False):
    canon = SITE + path
    consent = analytics = ""
    if GA_ID:
        regions = json.dumps(CONSENT_DENIED_REGIONS).replace('"', "'")
        consent = (
            "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
            "gtag('consent','default',{'analytics_storage':'denied','ad_storage':'denied','ad_user_data':'denied',"
            f"'ad_personalization':'denied','wait_for_update':500,'region':{regions}}});"
            "gtag('consent','default',{'analytics_storage':'granted','ad_storage':'granted',"
            "'ad_user_data':'granted','ad_personalization':'granted'});</script>\n")
        analytics = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>\n'
                     f"<script>gtag('js',new Date());gtag('config','{GA_ID}');</script>\n")
    ahrefs = (f'<script src="https://analytics.ahrefs.com/analytics.js" data-key="{AHREFS_KEY}" async></script>\n'
              if AHREFS_KEY else "")
    robots = '<meta name="robots" content="noindex,follow">\n' if noindex else ""
    lds = "".join(ldjson(o) for o in (ld or []))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{consent}{analytics}{ahrefs}<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{robots}<link rel="canonical" href="{esc(canon)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canon)}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:image" content="{SITE}/og-default.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#1F3A44">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preload" href="/fonts/inter-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/css/style.css?v={CSS_V}">
{lds}</head>
"""


def header(path):
    links = "".join(
        f'<a href="{u}"{" aria-current=" + chr(34) + "page" + chr(34) if path.startswith(u) else ""}>{esc(t)}</a>'
        for u, t in NAV)
    return f"""<body>
<a class="skip-link" href="#main-content">Skip to main content</a>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="/">{LOGO}<span>incident<span>atlas</span></span></a>
    <nav class="nav" aria-label="Main">{links}</nav>
  </div>
</header>
"""


def footer():
    feat = "".join(f'<li><a href="{place_url(BY_ID[i])}">{esc(BY_ID[i].get("short", BY_ID[i].get("name", "")) or BY_ID[i]["h1"])}</a></li>'
                   for i in P["featured"][:6] if BY_ID[i]["kind"] != "nps")
    top = sorted(PARKS.values(), key=lambda k: -k.total)[:6]
    parks = "".join(f'<li><a href="{k.url}">{esc(k.short)}</a></li>' for k in top)
    return f"""<footer class="site-footer">
  <div class="wrap">
    <div class="foot-grid">
      <div>
        <a class="brand" href="/">{LOGO}<span>incident<span>atlas</span></span></a>
        <p>A reference to deaths and serious incidents at parks, lakes, mountains and attractions, built from official records.</p>
      </div>
      <div><h2>Explore</h2><ul>
        <li><a href="/united-states/">United States map</a></li>
        <li><a href="/national-parks/">All national park units</a></li>
        <li><a href="/lists/national-parks-with-the-most-deaths/">Parks with the most deaths</a></li>
        <li><a href="/incidents/">Major incidents</a></li>
        <li><a href="/world/">World</a></li>
      </ul></div>
      <div><h2>Most searched</h2><ul>{feat}</ul></div>
      <div><h2>Most deaths</h2><ul>{parks}</ul></div>
    </div>
    <p class="foot-note">&copy; {TODAY.year} {SITE_NAME}.
      <a href="/about/">About</a> &middot; <a href="/about-the-data/">About the data</a> &middot; <a href="/contact/">Contact and corrections</a> &middot;
      <a href="/privacy/">Privacy</a> &middot; <a href="/terms/">Terms</a><br>
      Figures come from official sources linked on each page. We remember that every number is a person, and we write about them with respect.</p>
  </div>
</footer>
"""


def crumbs(items):
    parts = ['<a href="/">Home</a>']
    ld_items = [{"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"}]
    for i, (u, label) in enumerate(items, start=2):
        parts.append(f'<a href="{u}">{esc(label)}</a>' if u else esc(label))
        it = {"@type": "ListItem", "position": i, "name": label}
        if u:
            it["item"] = SITE + u
        ld_items.append(it)
    return ('<p class="crumbs">' + " &rsaquo; ".join(parts) + "</p>",
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": ld_items})


def page(path, title, desc, body, ld=None, hero="", noindex=False):
    if len(title) > TITLE_MAX and title.endswith(BRAND_SUFFIX):
        title = title[: -len(BRAND_SUFFIX)]
    TITLES_LEN[path] = len(title)
    if path in PAGES:
        sys.exit(f"duplicate path {path}")
    DESCS[path] = desc
    if noindex:
        NOINDEX.add(path)
    PAGES[path] = (head(title, desc, path, ld, noindex) + header(path) + hero
                   + f'<main id="main-content"><div class="wrap">\n{body}\n</div></main>\n'
                   + footer() + "</body>\n</html>\n")


def maps_link(query):
    url = "https://www.google.com/maps/search/?api=1&query=" + quote_plus(query)
    return (f'<p><a class="btn maplink" href="{esc(url)}" rel="noopener nofollow" target="_blank">'
            f'Open in Google Maps</a></p>')


def table(head_cells, rows, num_cols=(), caption=None):
    th = "".join(f'<th scope="col"{" class=num" if i in num_cols else ""}>{esc(h)}</th>' for i, h in enumerate(head_cells))
    trs = "".join("<tr>" + "".join(
        f'<td{" class=num" if i in num_cols else ""}>{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    cap = f"<caption>{esc(caption)}</caption>" if caption else ""
    return f'<div class="table-scroll"><table>{cap}<thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'


def hbars(items, title, sub=""):
    """items: [(label, value)] -> horizontal bar chart."""
    if not items:
        return ""
    mx = max(v for _, v in items) or 1
    lw, bw, rh = 230, 380, 26
    H = rh * len(items) + 4
    rows = []
    for i, (lab, v) in enumerate(items):
        y = i * rh
        w = max(2, v / mx * bw)
        rows.append(f'<text x="{lw - 8}" y="{y + 17}" text-anchor="end">{esc(lab)}</text>'
                    f'<rect class="bar" x="{lw}" y="{y + 4}" width="{w:.1f}" height="{rh - 9}" rx="3"/>'
                    f'<text class="val" x="{lw + w + 6:.1f}" y="{y + 17}">{n(v)}</text>')
    return (f'<figure class="figure"><p class="fig-title">{esc(title)}</p>'
            + (f'<p class="fig-sub">{esc(sub)}</p>' if sub else "")
            + f'<svg class="bars" viewBox="0 0 {lw + bw + 60} {H}" role="img" aria-label="{esc(title)}">'
            + "".join(rows) + "</svg></figure>")


def vbars(items, title, sub=""):
    """items: [(label, value)] in order -> column chart."""
    if not items:
        return ""
    mx = max(v for _, v in items) or 1
    cw, ch = 34, 150
    W = cw * len(items) + 10
    cols = []
    for i, (lab, v) in enumerate(items):
        h = v / mx * ch
        x = 5 + i * cw
        cols.append(f'<rect class="bar" x="{x + 4}" y="{ch - h + 18:.1f}" width="{cw - 8}" height="{max(h, 1):.1f}" rx="2"/>'
                    f'<text class="val" x="{x + cw / 2}" y="{ch - h + 13:.1f}" text-anchor="middle">{v}</text>'
                    f'<text x="{x + cw / 2}" y="{ch + 34}" text-anchor="middle">{esc(lab)}</text>')
    return (f'<figure class="figure"><p class="fig-title">{esc(title)}</p>'
            + (f'<p class="fig-sub">{esc(sub)}</p>' if sub else "")
            + f'<svg class="bars" viewBox="0 0 {W} {ch + 42}" role="img" aria-label="{esc(title)}">'
            + f'<line class="axis" x1="0" x2="{W}" y1="{ch + 18}" y2="{ch + 18}"/>'
            + "".join(cols) + "</svg></figure>")


def sources_block(srcs, extra=None):
    items = [f'<li><a href="{esc(u)}" rel="noopener nofollow" target="_blank">{esc(l)}</a></li>' for l, u in srcs]
    if extra:
        items += extra
    return f'<h2>Sources</h2><ol class="sources">{"".join(items)}</ol>'


def updated_line(checked=True):
    return (f'<p class="updated">Facts checked against the sources on {CHECKED}. Last updated {UPDATED}. '
            f'Spotted an error? <a href="/contact/">Tell us</a>.</p>')


# --------------------------------------------------------------------------
# NPS statistics helpers
# --------------------------------------------------------------------------

YEARS = list(range(2007, 2026))     # complete calendar years
CAUSE_ORDER = ["Drowning", "Motor Vehicle Crash", "Fall", "Suicide", "Undetermined",
               "Medical - During physical activity", "Medical - Not during physical activity",
               "Medical - Unknown", "Environmental", "Other Transportation", "Poisoning",
               "Homicide", "Wildlife Incident", "Legal Intervention", "Other"]
CAUSE_LABEL = {"Motor Vehicle Crash": "Motor vehicle crash", "Medical - During physical activity": "Medical, during activity",
               "Medical - Not during physical activity": "Medical, not during activity", "Medical - Unknown": "Medical, unknown",
               "Environmental": "Environmental (heat, cold, lightning)", "Other Transportation": "Other transport (aircraft, boats)",
               "Wildlife Incident": "Wildlife", "Legal Intervention": "Law enforcement"}


def cause_label(c):
    return CAUSE_LABEL.get(c, c)


def counts(rows, key):
    return Counter(r[key] for r in rows)


def year_of(r):
    return int(r["date"][:4])


def park_stats_html(pk, heading_level="h2"):
    rows = pk.rows
    by_cause = counts(rows, "cause").most_common()
    by_year = Counter(year_of(r) for r in rows)
    by_act = [(a, c) for a, c in counts(rows, "activity").most_common() if a not in ("Not Reported", "Suicide", "Homicide")][:8]
    by_age = counts(rows, "age")
    ages = ["0-14", "15-24", "25-34", "35-44", "45-54", "55-64", "65+"]
    sex = counts(rows, "sex")
    out = []
    out.append(hbars([(cause_label(c), k) for c, k in by_cause],
                     f"Deaths at {pk.short} by cause, 2007 to {NPS_THROUGH}",
                     "Before 2014 the NPS recorded only unintentional deaths, so suicides and medical deaths are counted from 2014."))
    if pk.total >= 10:
        out.append(vbars([(f"'{str(y)[2:]}", by_year.get(y, 0)) for y in YEARS],
                         f"Deaths at {pk.short} by year, 2007 to 2025",
                         "Complete calendar years only. Figures for 2020 onwards are provisional."))
    if by_act:
        out.append(table(["What the person was doing", "Deaths"], [[esc(a), n(c)] for a, c in by_act], num_cols=(1,),
                         caption=f"Most common activities at the time of death, {pk.short}"))
    age_rows = [[a, n(by_age.get(a, 0))] for a in ages if by_age.get(a)]
    if age_rows:
        out.append(table(["Age group", "Deaths"], age_rows, num_cols=(1,), caption="Deaths by age group"))
    m, f = sex.get("Male", 0), sex.get("Female", 0)
    if m + f:
        out.append(f"<p>{plural(m, 'man', 'men')} and {plural(f, 'woman', 'women')} are recorded"
                   + (f"; {n(pk.total - m - f)} records do not state sex" if pk.total - m - f else "") + ".</p>")
    return "\n".join(out)


def park_lead(pk):
    by_cause = counts(pk.rows, "cause").most_common()
    named = [(c, k) for c, k in by_cause if c != "Undetermined"][:3]
    parts = ", ".join(f"{cause_label(c).lower()} ({n(k)})" for c, k in named)
    rank = sorted(PARKS.values(), key=lambda k: -k.total).index(pk) + 1
    rank_txt = f" That is the {ordinal(rank)} highest total of any park unit." if rank <= 20 else ""
    return (f"The National Park Service recorded {plural(pk.total, 'death')} at {esc(pk.display)} between "
            f"January 2007 and {NPS_THROUGH}.{rank_txt}" + (f" The most common causes were {parts}." if parts else ""))


def ordinal(k):
    return f"{k}{'th' if 11 <= k % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


# --------------------------------------------------------------------------
# Hand-written page helpers
# --------------------------------------------------------------------------

def facts_html(facts):
    if not facts:
        return ""
    return '<div class="facts">' + "".join(f"<div class=fact><b>{esc(a)}</b><span>{esc(b)}</span></div>" for a, b in facts) + "</div>"


def sections_html(secs):
    out = []
    for s in secs or []:
        out.append(f"<h2>{esc(s['h'])}</h2>" + "".join(f"<p>{esc(p)}</p>" for p in s["p"]))
    return '<div class="prose">' + "".join(out) + "</div>" if out else ""


def timeline_html(tl):
    if not tl:
        return ""
    return "<h2>Timeline</h2><ol class=timeline>" + "".join(f"<li><b>{esc(d)}</b>{esc(t)}</li>" for d, t in tl) + "</ol>"


def place_table_html(t):
    if not t:
        return ""
    return (table(t["head"], [[esc(c) for c in r] for r in t["rows"]], num_cols=tuple(range(1, len(t["head"]))), caption=t["caption"])
            + (f'<p class="fig-sub">{esc(t["note"])}</p>' if t.get("note") else ""))


def short_name(p):
    return p.get("short") or p.get("name")


# --------------------------------------------------------------------------
# Builders
# --------------------------------------------------------------------------

def place_states():
    """state code -> list of (name, url, kind) for indexable places."""
    m = defaultdict(list)
    for pk in PARKS.values():
        if pk.indexed:
            for st in pk.states:
                m[st].append(pk)
    return m


STATE_PARKS = place_states()
STATE_HAND = defaultdict(list)
for p in PLACES:
    if p["kind"] != "nps" and p["country"] == "united-states" and not p.get("parent_nps") and not p.get("parent"):
        STATE_HAND[p["region"]].append(p)


def state_place_count(ab):
    return len(STATE_PARKS.get(ab, [])) + len(STATE_HAND.get(ab, []))


def us_map_figure(title="Select a state"):
    counts_ = {ab: state_place_count(ab) for ab in TILE_GRID}
    bins = [2, 4, 8, 14, 10 ** 6]
    fills, links, tips = {}, {}, {}
    for ab, k in counts_.items():
        if not k:
            continue
        i = next(j for j, b in enumerate(bins) if k <= b)
        fills[ab] = (RAMP[i], RAMP_INK[i])
        links[ab] = state_url(ab)
        tips[ab] = f"{STATE_NAMES[ab]}: {plural(k, 'place')}"
    legend = "".join(f'<li><span class="sw" style="background:{RAMP[i]}"></span>{lab}</li>'
                     for i, lab in enumerate(["1 to 2 places", "3 to 4", "5 to 8", "9 to 14", "15 or more"]))
    terr = " &middot; ".join(f'<a href="{state_url(t)}">{STATE_NAMES[t]}</a>' for t in TERRITORIES if state_place_count(t))
    return (f'<figure class="figure"><p class="fig-title">{esc(title)}</p>'
            f'<p class="fig-sub">Darker states have more places documented on this site, not more danger. Grey states have no pages yet.</p>'
            f'{tile_map(fills, links, tips)}<ul class="legend">{legend}</ul>'
            + (f'<p class="fig-sub">Territories: {terr}</p>' if terr else "") + "</figure>")


def build_home():
    feat = []
    for i in P["featured"]:
        p = BY_ID[i]
        url = place_url(p)
        if p["kind"] == "nps":
            pk = PARKS[p["nps"]]
            name, blurb = pk.short, f"{plural(pk.total, 'recorded death')} since 2007"
        else:
            name = short_name(p)
            blurb = p["type"]
        feat.append(f'<li><a class="card" href="{url}"><b>{esc(name)}</b><span>{esc(blurb)}</span></a></li>')
    top = sorted(PARKS.values(), key=lambda k: -k.total)[:10]
    rows = [[f'<a href="{k.url}">{esc(k.display)}</a>', STATE_NAMES[k.state], n(k.total)] for k in top]
    hero = """<section class="hero"><div class="wrap">
<h1>Deaths and serious incidents, place by place</h1>
<p>Official records for national parks, lakes, mountains and attractions, with the context behind the numbers and the safety advice that goes with them.</p>
</div></section>"""
    total = len(ROWS)
    body = f"""{us_map_figure("Explore the United States by state")}
<h2>Most searched places and incidents</h2>
<ul class="cards">{''.join(feat)}</ul>
<h2>National park units with the most recorded deaths</h2>
<p>The National Park Service recorded {n(total)} deaths across {len(PARKS)} park units from January 2007 to {NPS_THROUGH}. These ten account for more than a third of them. Parks with the most visitors and the most roads and water usually have the highest totals.</p>
{table(["Park unit", "State", "Deaths"], rows, num_cols=(2,))}
<p><a href="/national-parks/">See all {len(PARKS)} park units</a> &middot; <a href="/lists/national-parks-with-the-most-deaths/">Parks with the most deaths</a></p>
<h2>Around the world</h2>
{world_list()}
<p class="note"><strong>About this site.</strong> We publish counts and facts from official sources, link every source, and do not publish photos of victims or graphic detail. <a href="/about-the-data/">How the data works</a>.</p>"""
    page("/", "Incident Atlas: Deaths and Serious Incidents by Place",
         "Deaths and serious incidents at US national parks, lakes, mountains and attractions, from official records. Explore by state map, park or major incident.",
         body, [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"}], hero=hero)


def world_list():
    by_cont = defaultdict(list)
    for slug, c in COUNTRIES.items():
        by_cont[c["continent"]].append(slug)
    items = []
    for cont in sorted(by_cont):
        lis = "".join(f'<li><a href="/{s}/">{esc(COUNTRIES[s]["name"])}</a></li>' for s in sorted(by_cont[cont], key=lambda s: COUNTRIES[s]["name"]))
        items.append(f"<li><h3>{esc(cont)}</h3><ul>{lis}</ul></li>")
    return f'<ul class="country-list">{"".join(items)}</ul>'


def build_world():
    c, cld = crumbs([(None, "World")])
    rows = []
    for slug, co in sorted(COUNTRIES.items(), key=lambda kv: kv[1]["name"]):
        k = len([p for p in PLACES if p.get("country") == slug and p["kind"] != "nps"]) + (len([pk for pk in PARKS.values() if pk.indexed]) if slug == "united-states" else 0)
        rows.append([f'<a href="/{slug}/">{esc(co["name"])}</a>', esc(co["continent"]), n(k)])
    body = f"""{c}<h1>Deaths and serious incidents around the world</h1>
<p class="answer"><strong>Incident Atlas covers {len(COUNTRIES)} countries so far.</strong> The United States has the most pages because the National Park Service publishes death records for every park unit. Elsewhere we cover the mountains, volcanoes and attractions people most often search for, using official reports and court records.</p>
{world_list()}
{table(["Country", "Continent", "Pages"], rows, num_cols=(2,))}"""
    page("/world/", "Deaths and Serious Incidents Around the World | Incident Atlas",
         "Deaths and serious incidents by country: Everest, K2, the Matterhorn, Mont Blanc, Ben Nevis, Kilimanjaro and US national parks, from official records.",
         body, [cld])


def build_countries():
    for slug, co in COUNTRIES.items():
        if slug == "united-states":
            continue
        places = [p for p in PLACES if p.get("country") == slug and p["kind"] == "place"]
        regions = sorted({p["region"] for p in places if p.get("region")})
        c, cld = crumbs([("/world/", "World"), (None, co["name"])])
        cards = "".join(f'<li><a class="card" href="{p["path"]}"><b>{esc(p["name"])}</b><span>{esc(p["type"])}'
                        + (f', {esc(p["region"])}' if p.get("region") else "") + "</span></a></li>" for p in places)
        names = ", ".join(p["name"] for p in places)
        body = f"""{c}<h1>Deaths and serious incidents in {esc(co['name'])}</h1>
<p class="answer"><strong>{plural(len(places), 'place')} in {esc(co['name'])} so far: {esc(names)}.</strong> Each page sets out what happened, the official figures and the sources.</p>
<ul class="cards">{cards}</ul>"""
        desc = f"Deaths and serious incidents in {co['name']}: {names}. What happened, official figures and sources, written with respect for the people involved."
        if len(desc) < 120:
            desc = desc[:-1] + ", with safety advice for visitors."
        page(f"/{slug}/", f"Deaths and Serious Incidents in {co['name']} | Incident Atlas", desc[:160], body, [cld])
        for reg in regions:
            rp = [p for p in places if p.get("region") == reg]
            c2, cld2 = crumbs([("/world/", "World"), (f"/{slug}/", co["name"]), (None, reg)])
            cards2 = "".join(f'<li><a class="card" href="{p["path"]}"><b>{esc(p["name"])}</b><span>{esc(p["type"])}</span></a></li>' for p in rp)
            nm = ", ".join(p["name"] for p in rp)
            page(f"/{slug}/{slugify(reg)}/", f"Deaths and Serious Incidents in {reg}, {co['name']} | Incident Atlas",
                 f"Deaths and serious incidents in {reg}, {co['name']}: {nm}. What happened, the official findings and the sources, written with care.".ljust(120, " ")[:160].rstrip(),
                 f"{c2}<h1>Deaths and serious incidents in {esc(reg)}</h1><p class=answer><strong>{plural(len(rp), 'place')} in {esc(reg)} so far.</strong></p><ul class=cards>{cards2}</ul>",
                 [cld2], noindex=len(rp) < 2)


def build_us():
    c, cld = crumbs([(None, "United States")])
    rows = []
    for ab in sorted(STATE_NAMES, key=lambda a: STATE_NAMES[a]):
        k = state_place_count(ab)
        if not k:
            continue
        deaths = sum(len(BY_PARK[pk.name]) for pk in PARKS.values() if pk.state == ab)
        rows.append([f'<a href="{state_url(ab)}">{STATE_NAMES[ab]}</a>', n(k), n(deaths)])
    body = f"""{c}<h1>Deaths and serious incidents in the United States, by state</h1>
<p class="answer"><strong>Select a state to see its national park units, lakes, caves and other places.</strong> National park figures come from the National Park Service's death records for January 2007 to {NPS_THROUGH}, which cover {n(len(ROWS))} deaths in {len(PARKS)} park units.</p>
{us_map_figure()}
{table(["State", "Places", "Deaths in national park units (main state)"], rows, num_cols=(1, 2))}
<p class="fig-sub">A park unit that spans several states is counted under its main state in the deaths column.</p>"""
    page("/united-states/", "US Deaths and Incidents by State: Interactive Map | Incident Atlas",
         f"Clickable US state map of deaths and serious incidents at national parks, lakes, caves and attractions. NPS records cover {n(len(ROWS))} deaths since 2007.",
         body, [cld])


def build_states():
    for ab in STATE_NAMES:
        parks = sorted(STATE_PARKS.get(ab, []), key=lambda k: -k.total)
        hand = STATE_HAND.get(ab, [])
        if not parks and not hand and not any(pk.state == ab for pk in PARKS.values()):
            continue
        name = STATE_NAMES[ab]
        c, cld = crumbs([("/united-states/", "United States"), (None, name)])
        main_parks = [pk for pk in PARKS.values() if pk.state == ab]
        deaths = sum(pk.total for pk in main_parks)
        all_parks_rows = [[f'<a href="{pk.url}">{esc(pk.display)}</a>', n(pk.total)] for pk in parks]
        other = sorted([pk for pk in main_parks if not pk.indexed], key=lambda k: -k.total)
        hand_cards = "".join(f'<li><a class="card" href="{p["path"]}"><b>{esc(p["name"])}</b><span>{esc(p["type"])}</span></a></li>' for p in hand)
        loc = ""
        if ab in TILE_GRID:
            loc = f'<figure class="figure" style="max-width:420px">{tile_map(highlight=ab, links={a: state_url(a) for a in TILE_GRID if state_place_count(a)})}</figure>'
        lead = []
        if parks:
            lead.append(f"{plural(len(parks), 'national park unit')} with published death records")
        if hand:
            lead.append(f"{plural(len(hand), 'other place')} ({', '.join(p['name'] for p in hand)})")
        lead_txt = " and ".join(lead)
        body = [c, f"<h1>Deaths and serious incidents in {esc(name)}</h1>",
                f'<p class="answer"><strong>{esc(name)} has {lead_txt} on this site.</strong>'
                + (f" The National Park Service recorded {plural(deaths, 'death')} in park units based in {esc(name)} from January 2007 to {NPS_THROUGH}." if deaths else "")
                + "</p>", loc]
        if hand:
            body.append(f"<h2>Places in {esc(name)}</h2><ul class=cards>{hand_cards}</ul>")
        if parks:
            body.append(f"<h2>National park units in {esc(name)}</h2>")
            body.append(table(["Park unit", "Deaths since 2007"], all_parks_rows, num_cols=(1,)))
        if other:
            body.append("<p class=fig-sub>Smaller units with fewer than five recorded deaths: "
                        + ", ".join(f'<a href="{pk.url}">{esc(pk.display)}</a> ({pk.total})' for pk in other) + ".</p>")
        idx = len(parks) + len(hand)
        for title in (f"Deaths in {name}: National Parks, Lakes and Incidents",
                      f"Deaths in {name}: National Parks and Incidents",
                      f"Deaths and Incidents in {name}", f"{name} Deaths and Incidents"):
            if len(title) <= TITLE_MAX:
                break
        desc = (f"Deaths and serious incidents in {name}: {lead_txt}. Official NPS figures by cause and year, with safety notes and sources.")
        if len(desc) > 160:
            desc = f"Deaths and serious incidents in {name}: national park units and other places, with official NPS figures by cause and year and safety notes."
        if len(desc) < 120:
            desc = desc[:-1] + ", plus what visitors should know."
        page(state_url(ab), title, desc[:160], "\n".join(body), [cld], noindex=idx == 0)


def build_parks():
    for pk in PARKS.values():
        ex = pk.extra or {}
        st = pk.state
        reg_url = state_url(st)
        c, cld = crumbs([("/united-states/", "United States"), (reg_url, STATE_NAMES[st]), (None, pk.short)])
        suicides = sum(1 for r in pk.rows if r["cause"] == "Suicide")
        kids = sorted(pk.children, key=lambda p: p["name"])
        kid_cards = "".join(f'<li><a class="card" href="{p["path"]}"><b>{esc(short_name(p))}</b><span>{esc(p["type"])}</span></a></li>' for p in kids)
        nearby = [o for o in STATE_PARKS.get(st, []) if o is not pk][:8]
        h1 = ex.get("h1") or f"{pk.display} deaths by cause and year"
        lead = ex.get("lead")
        lead_html = f'<p class="answer"><strong>{esc(lead)}</strong></p><p>{park_lead(pk)}</p>' if lead else f'<p class="answer"><strong>{park_lead(pk)}</strong></p>'
        states_txt = ", ".join(STATE_NAMES[s] for s in pk.states[:4]) + (" and other states" if len(pk.states) > 4 else "")
        body = [c, f"<h1>{esc(h1)}</h1>", lead_html,
                facts_html([[n(pk.total), "deaths recorded, 2007 to Feb 2026"],
                            [n(sum(1 for r in pk.rows if r['intent'] == 'Unintentional')), "unintentional (accidents)"],
                            [states_txt, "location"]])]
        if kids:
            body.append(f"<h2>Places and incidents in {esc(pk.short)}</h2><ul class=cards>{kid_cards}</ul>")
        body.append(sections_html(ex.get("sections")))
        body.append(f"<h2>Recorded deaths at {esc(pk.short)}</h2>")
        body.append(park_stats_html(pk))
        body.append(f'<div class="prose"><h2>About these figures</h2><p>The figures come from the National Park Service mortality data, released under the Freedom of Information Act, which lists each death recorded in a park unit with its date, cause, intent, age group and activity. They do not include names. Before 2014 the NPS recorded only unintentional deaths, and figures from 2020 onwards are provisional and may change. A high total usually reflects how many people visit and how much road and water a park has, not how dangerous it is for an individual visitor. <a href="/about-the-data/">More about the data</a>.</p></div>')
        if suicides:
            body.append(CRISIS)
        body.append(maps_link(pk.display + ", " + STATE_NAMES[st]))
        if nearby:
            body.append(f"<h2>Other park units in {esc(STATE_NAMES[st])}</h2><ul class=cards>"
                        + "".join(f'<li><a class="card" href="{o.url}"><b>{esc(o.short)}</b><span>{plural(o.total, "death")} since 2007</span></a></li>' for o in nearby)
                        + "</ul>")
        srcs = [["National Park Service, mortality data CY2007 to CY2026", NPS_SOURCE]] + [list(s) for s in ex.get("sources", [])]
        body.append(sources_block(srcs))
        body.append(updated_line())
        title = ex.get("title")
        if not title:
            for t in (f"{pk.display} Deaths: {n(pk.total)} Since 2007 by Cause",
                      f"{pk.display} Deaths: {n(pk.total)} Since 2007",
                      f"{pk.short} Deaths: {n(pk.total)} Since 2007",
                      f"{pk.short} Deaths Since 2007",
                      f"{abbrev(pk.short)} Deaths: {n(pk.total)} Since 2007",
                      f"{abbrev(pk.short)} Deaths Since 2007"):
                title = t
                if len(t) <= TITLE_MAX:
                    break
        top_causes = ", ".join(cause_label(c_).lower() for c_, _ in counts(pk.rows, "cause").most_common(3) if c_ != "Undetermined")
        desc = ex.get("desc") or f"{pk.display} recorded {plural(pk.total, 'death')} from 2007 to February 2026, per NPS records. Leading causes: {top_causes}. Figures by year and age."
        if len(desc) > 160:
            desc = f"{pk.short} recorded {plural(pk.total, 'death')} from 2007 to February 2026 in NPS records. Leading causes: {top_causes}. Figures by year and age."
        if len(desc) > 160:
            desc = f"{pk.short} recorded {plural(pk.total, 'death')} from 2007 to early 2026 in NPS records. Causes: {top_causes}."
        if len(desc) < 120:
            desc = desc[:-1] + ", with what visitors should know and the official source."
        if len(desc) > 160:
            desc = desc[:157].rsplit(" ", 1)[0] + "."
        ld = [cld, {"@context": "https://schema.org", "@type": "Dataset", "name": f"Deaths recorded at {pk.display}, 2007 to 2026",
                    "description": desc, "creator": {"@type": "Organization", "name": "National Park Service"},
                    "isBasedOn": NPS_SOURCE, "license": DATA_LICENSE, "temporalCoverage": "2007-01-01/2026-02-20"}]
        page(pk.url, title, desc, "\n".join(x for x in body if x), ld, noindex=not pk.indexed)


def build_hand_pages():
    for p in PLACES:
        if p["kind"] == "nps":
            continue
        cslug, reg, reg_url = region_of(p)
        co = COUNTRIES[cslug]
        trail = []
        if cslug == "united-states":
            trail.append(("/united-states/", "United States"))
        else:
            trail += [("/world/", "World"), (f"/{cslug}/", co["name"])]
        if reg:
            trail.append((reg_url, reg))
        parent = None
        if p.get("parent_nps"):
            parent = PARKS[p["parent_nps"]]
            trail.append((parent.url, parent.short))
        if p.get("parent"):
            par = BY_ID[p["parent"]]
            trail.append((par["path"], par["name"]))
        trail.append((None, short_name(p)))
        c, cld = crumbs(trail)
        body = [c, f'<p><span class="tag">{esc(p["type"])}</span>{"<span class=tag>Incident</span>" if p["kind"] == "incident" else ""}</p>',
                f"<h1>{esc(p['h1'])}</h1>", f'<p class="answer"><strong>{esc(p["lead"])}</strong></p>',
                facts_html(p.get("facts")), place_table_html(p.get("table")), sections_html(p.get("sections")),
                timeline_html(p.get("timeline"))]
        kids = p.get("_children", []) + [BY_ID[r] for r in p.get("related", []) if BY_ID[r] not in p.get("_children", [])]
        if kids:
            body.append("<h2>Related incidents</h2><ul class=cards>" + "".join(
                f'<li><a class="card" href="{k["path"]}"><b>{esc(short_name(k))}</b><span>{esc(k["type"])}</span></a></li>' for k in kids) + "</ul>")
        if parent:
            body.append(f'<h2>{esc(parent.short)}: the wider record</h2><p>The National Park Service recorded {plural(parent.total, "death")} at '
                        f'<a href="{parent.url}">{esc(parent.display)}</a> from January 2007 to {NPS_THROUGH}, from all causes. '
                        f'See the <a href="{parent.url}">full breakdown by cause and year</a>.</p>')
        if p.get("safety"):
            body.append(f'<h2>Safety</h2><p class="note">{esc(p["safety"])}</p>')
        if p.get("maps"):
            body.append(maps_link(p["maps"]))
        body.append(sources_block(p["sources"]))
        body.append(updated_line())
        ld = [cld, {"@context": "https://schema.org", "@type": "Article", "headline": p["h1"], "description": p["desc"],
                    "dateModified": TODAY.isoformat(), "author": {"@type": "Organization", "name": SITE_NAME},
                    "publisher": {"@type": "Organization", "name": SITE_NAME}}]
        page(p["path"], p["title"], p["desc"], "\n".join(x for x in body if x), ld)


def build_national_parks():
    c, cld = crumbs([(None, "National parks")])
    parks = sorted(PARKS.values(), key=lambda k: (-k.total, k.display))
    rows = [[f'<a href="{k.url}">{esc(k.display)}</a>', ", ".join(k.states[:3]) + ("..." if len(k.states) > 3 else ""), n(k.total),
             n(sum(1 for r in k.rows if r["cause"] == "Drowning")), n(sum(1 for r in k.rows if r["cause"] == "Fall")),
             n(sum(1 for r in k.rows if r["cause"] == "Motor Vehicle Crash"))] for k in parks]
    tot = Counter(r["cause"] for r in ROWS)
    body = f"""{c}<h1>Deaths in US national park units, 2007 to 2026</h1>
<p class="answer"><strong>The National Park Service recorded {n(len(ROWS))} deaths in {len(PARKS)} park units from January 2007 to {NPS_THROUGH}.</strong> The most common causes were drownings ({n(tot['Drowning'])}), motor vehicle crashes ({n(tot['Motor Vehicle Crash'])}), suicides ({n(tot['Suicide'])}, recorded from 2014) and falls ({n(tot['Fall'])}).</p>
{hbars([(cause_label(c_), k) for c_, k in tot.most_common()], "All recorded deaths in park units by cause, 2007 to " + NPS_THROUGH, "Suicides and medical deaths were recorded only from 2014.")}
<h2>Every park unit with a recorded death</h2>
{table(["Park unit", "State", "Deaths", "Drownings", "Falls", "Vehicle crashes"], rows, num_cols=(2, 3, 4, 5))}
{CRISIS}
{sources_block([["National Park Service, mortality data CY2007 to CY2026", NPS_SOURCE]])}
{updated_line()}"""
    page("/national-parks/", "Deaths in US National Parks: All Park Units 2007-2026 | Incident Atlas",
         f"Recorded deaths in all {len(PARKS)} US national park units with a death since 2007, from NPS records: totals, drownings, falls and vehicle crashes for each park.",
         body, [cld])

    c, cld = crumbs([("/national-parks/", "National parks"), (None, "Most deaths")])
    full = [y for y in YEARS if y >= 2014]
    top = sorted(PARKS.values(), key=lambda k: -sum(1 for r in k.rows if 2014 <= year_of(r) <= 2025))[:25]
    rows = []
    for i, k in enumerate(top, 1):
        sub = [r for r in k.rows if 2014 <= year_of(r) <= 2025]
        lead_c = Counter(r["cause"] for r in sub if r["cause"] != "Undetermined").most_common(1)
        rows.append([str(i), f'<a href="{k.url}">{esc(k.display)}</a>', STATE_NAMES[k.state], n(len(sub)),
                     f"{len(sub) / len(full):.1f}", cause_label(lead_c[0][0]) if lead_c else ""])
    body = f"""{c}<h1>The 25 national park units with the most deaths</h1>
<p class="answer"><strong>Lake Mead National Recreation Area recorded the most deaths of any US national park unit from 2014 to 2025, followed by Grand Canyon and Yosemite.</strong> This list uses 2014 to 2025 because from 2014 the NPS recorded deaths of every kind, not only accidents.</p>
{table(["Rank", "Park unit", "State", "Deaths 2014 to 2025", "Per year", "Most common cause"], rows, num_cols=(0, 3, 4))}
<div class="prose"><h2>Most deaths does not mean most dangerous</h2>
<p>Parks at the top of this list are among the most visited in the system, and several are crossed by busy roads or are built around large reservoirs. Visitor numbers are not part of this list, so it shows where the most deaths happen, not the risk to any one visitor. Parkways such as the Blue Ridge Parkway and Natchez Trace Parkway rank high mainly because of road traffic.</p></div>
{CRISIS}
{sources_block([["National Park Service, mortality data CY2007 to CY2026", NPS_SOURCE]])}
{updated_line()}"""
    page("/lists/national-parks-with-the-most-deaths/", "Most Dangerous National Parks? The 25 With the Most Deaths",
         "The 25 US national park units with the most recorded deaths from 2014 to 2025, from NPS records, with deaths per year and the most common cause for each park.",
         body, [cld])


def build_incidents():
    c, cld = crumbs([(None, "Major incidents")])
    inc = [p for p in PLACES if p["kind"] != "nps" and (p["kind"] == "incident" or p["type"] in ("Volcano", "Theme park", "Cave", "Beach"))]
    cards = "".join(f'<li><a class="card" href="{p["path"]}"><b>{esc(short_name(p))}</b><span>{esc(p["type"])}, {esc(COUNTRIES[p["country"]]["name"])}</span></a></li>' for p in inc)
    body = f"""{c}<h1>Major incidents</h1>
<p class="answer"><strong>Single events that changed how places are managed or that people still ask about years later.</strong> Each page gives the timeline, the official findings and links to the sources.</p>
<ul class="cards">{cards}</ul>"""
    page("/incidents/", "Major Incidents: Caves, Mountains, Volcanoes and Rides | Incident Atlas",
         "Major incidents at caves, mountains, beaches and theme parks, from Nutty Putty Cave to the 1910 Wellington avalanche: what happened, the findings and sources.",
         body, [cld])


def email_link():
    return f'<!--email_off--><a href="mailto:{EMAIL}">{EMAIL}</a><!--/email_off-->'


def build_static_pages():
    c, cld = crumbs([(None, "About the data")])
    page("/about-the-data/", "About the Data: Sources and Methods | Incident Atlas",
         "Where Incident Atlas figures come from: the NPS mortality data, official reports and court records. What is counted, what is not, and how pages are checked.",
         f"""{c}<h1>About the data</h1><div class="prose">
<p class="answer"><strong>Every figure on Incident Atlas comes from an official source that is linked on the page.</strong> We do not estimate or invent numbers.</p>
<h2>US national park units</h2>
<p>The park pages use the <a href="{NPS_SOURCE}" rel="noopener nofollow">National Park Service mortality data</a>, released under the Freedom of Information Act. It lists {n(len(ROWS))} deaths in {len(PARKS)} park units from 1 January 2007 to {NPS_THROUGH}, each with the date, park, cause, intent (unintentional, intentional, medical or undetermined), sex, age group and activity. It contains no names.</p>
<ul>
<li><strong>Before 2014</strong> the NPS collected data only on unintentional deaths such as drownings, crashes and falls. From 2014 it records all deaths, including suicides and medical deaths. Totals before and after 2014 are therefore not directly comparable.</li>
<li><strong>2020 onwards</strong> is provisional and may change as the NPS validates records.</li>
<li>Two renamed units are merged: New River Gorge National River into New River Gorge National Park and Preserve, and the Yorktown Battlefield entry into Colonial National Historical Park.</li>
<li>Pages for park units with fewer than {MIN_INDEX} recorded deaths are kept out of search engines because there is too little to say.</li>
</ul>
<h2>Other places and incidents</h2>
<p>Pages for lakes, caves, mountains, volcanoes and theme parks are written by hand from agency statistics, coroner and court findings, and established reference works, which are listed at the end of each page with the date we checked them.</p>
<h2>How we write about people</h2>
<p>We name people only when officials released their names and the case was widely reported, never in page titles, and never when the person was a child. We do not publish photographs of victims or graphic detail. Families can ask us to remove a name at {email_link()}.</p>
<h2 id="license">License and reuse</h2>
<p>The NPS mortality records are a work of the US federal government and are in the public domain. Our own compilations of them (the park tables, counts by cause, year and activity, and the rankings) are published under the <a href="{DATA_LICENSE}" rel="license noopener">Creative Commons Attribution 4.0 International license (CC BY 4.0)</a>. You may copy, adapt and republish them, including commercially, if you credit Incident Atlas with a link to the page you used. The written text on hand-made place and incident pages is not covered by this license; quote it briefly with a link.</p>
<h2>Counting and risk</h2>
<p>A place with many deaths is not necessarily more dangerous for any one visitor. Busy parks, long roads and big reservoirs see more deaths because more people are there. Where a source gives visitor numbers we say so.</p>
</div>{updated_line()}""", [cld])

    c, cld = crumbs([(None, "About")])
    page("/about/", "About Incident Atlas",
         "Incident Atlas is an independent reference to deaths and serious incidents by place, built from official records and written with respect for those involved.",
         f"""{c}<h1>About Incident Atlas</h1><div class="prose">
<p>Incident Atlas is an independent reference to deaths and serious incidents at national parks, lakes, mountains, caves and attractions. People look these facts up before a trip, after hearing a news story, or to understand a place better. Search results are often scattered across forums and old news stories, so we bring the official figures together in one place, place by place.</p>
<h2>What we promise</h2>
<ul>
<li><strong>Official sources.</strong> Figures come from agencies, coroners and courts, linked on every page.</li>
<li><strong>Respect.</strong> No sensational headlines, no victim photos, no graphic detail.</li>
<li><strong>Context.</strong> We explain what the numbers mean and add the safety advice that goes with them.</li>
<li><strong>Corrections.</strong> If something is wrong, tell us at {email_link()} and we will fix it.</li>
</ul></div>""", [cld])

    c, cld = crumbs([(None, "Contact")])
    page("/contact/", "Contact and Corrections | Incident Atlas",
         "Contact Incident Atlas to report an error, send a correction with a source, or ask for a name to be removed. We read every message and act on corrections fast.",
         f"""{c}<h1>Contact and corrections</h1><div class="prose">
<p>Email us at {email_link()}.</p>
<p>Please include a link to an official source with any correction. Family members can ask us to remove a name from any page and we will do so.</p></div>""", [cld])

    c, cld = crumbs([(None, "Privacy")])
    page("/privacy/", "Privacy Policy | Incident Atlas",
         "Incident Atlas privacy policy: no accounts and no forms. How hosting, analytics and any future advertising handle data, and how to contact us about your rights.",
         f"""{c}<h1>Privacy policy</h1><div class="prose">
<p>Last updated {UPDATED}.</p>
<p>Incident Atlas ({DOMAIN}) is a reference website. You do not need an account and there are no forms.</p>
<h2>Hosting</h2>
<p>The site is hosted on GitHub Pages. GitHub may log technical data such as your IP address when your browser requests a page, as described in GitHub's privacy statement.</p>
<h2>Analytics and advertising</h2>
<p>We use Google Analytics 4 to count visits and see which pages are read. In the European Economic Area, the United Kingdom and Switzerland it runs with analytics storage denied by default. We also use Ahrefs Web Analytics, which sets no cookies and collects no personal data.</p>
<p>We may use advertising to fund the site later. Where these services set cookies or process personal data, visitors in the European Economic Area, the United Kingdom and Switzerland are asked for consent first. Third-party vendors, including Google, may use cookies to serve ads based on prior visits to this or other websites. You can opt out of personalised advertising at <a href="https://adssettings.google.com/" rel="noopener">Google Ads Settings</a>.</p>
<h2>Your rights</h2>
<p>We hold no accounts or profiles, but you can contact us with any request at {email_link()}.</p></div>""", [cld])

    c, cld = crumbs([(None, "Terms")])
    page("/terms/", "Terms of Use | Incident Atlas",
         "Incident Atlas terms of use: general information from official sources, not safety, legal or medical advice. Check current conditions with the managing agency.",
         f"""{c}<h1>Terms of use</h1><div class="prose">
<p>Last updated {UPDATED}.</p>
<p>The content on {DOMAIN} is general information from public sources. It is not safety, legal or medical advice. Conditions at parks, lakes and mountains change; check with the managing agency before you go.</p>
<p>Data tables built from the NPS mortality data may be reused under CC BY 4.0, as explained on <a href="/about-the-data/#license">About the data</a>. Other text on the site may be quoted briefly with a link.</p>
<p>The site is provided as is, without warranties of any kind. To the extent permitted by law we accept no liability for loss arising from use of the site.</p>
<p>Questions: {email_link()}.</p></div>""", [cld])

    PAGES["/404.html"] = (head("Page not found | Incident Atlas", "Page not found.", "/404.html", noindex=True) + header("/404.html")
                          + FIX_AMP_JS
                          + '<main id="main-content"><div class="wrap"><h1>Page not found</h1><p>That page does not exist. '
                            'Try the <a href="/united-states/">US state map</a> or <a href="/national-parks/">all national park units</a>.</p></div></main>\n'
                          + footer() + "</body>\n</html>\n")


# Google Alerts, Facebook and X share links sometimes glue their tracking onto
# the path with "&" instead of "?" (/national-parks/&ct=ga&cd=...), which 404s.
# The 404 page cuts the path at the first "&" (or "%26") and redirects there,
# keeping any real query string. No loop: the cleaned path has no "&".
FIX_AMP_JS = ("<script>(function(){var p=location.pathname,i=p.search(/&|%26/i);"
              "if(i>0){location.replace(p.slice(0,i)+location.search+location.hash);}})();</script>\n")


# --------------------------------------------------------------------------
# Output and checks
# --------------------------------------------------------------------------

def check():
    errors, seen, titles = [], {}, {}
    for path, k in TITLES_LEN.items():
        if k > TITLE_MAX and path not in NOINDEX:
            errors.append(f"title length {k} on {path}")
    for path, d in DESCS.items():
        if not 120 <= len(d) <= 160:
            errors.append(f"description length {len(d)} on {path}: {d}")
        if d in seen:
            errors.append(f"duplicate description on {path} and {seen[d]}")
        seen[d] = path
    for path, doc in PAGES.items():
        t = re.search(r"<title>(.*?)</title>", doc).group(1)
        if t in titles:
            errors.append(f"duplicate title on {path} and {titles[t]}")
        titles[t] = path
        for href in re.findall(r'href="(/[^"#?]*)', doc):
            if href in PAGES or (STATIC / href.lstrip("/")).exists() or href == "/favicon.svg":
                continue
            errors.append(f"broken link {href} on {path}")
        if "—" in doc:
            errors.append(f"em dash on {path}")
    if errors:
        sys.exit("QC failed:\n  " + "\n  ".join(sorted(set(errors))))


def write():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(STATIC, OUT)
    for path, doc in PAGES.items():
        f = OUT / path.lstrip("/")
        if path.endswith("/"):
            f = f / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(doc, encoding="utf-8")
    (OUT / "favicon.svg").write_text(FAVICON, encoding="utf-8")
    (OUT / "CNAME").write_text(DOMAIN + "\n")
    (OUT / ".nojekyll").write_text("")
    urls = sorted(p for p in PAGES if p.endswith("/") and p not in NOINDEX)
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{SITE}{u}</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n" for u in urls) + "</urlset>\n")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    return len(urls)


def main():
    build_home()
    build_world()
    build_countries()
    build_us()
    build_states()
    build_parks()
    build_hand_pages()
    build_national_parks()
    build_incidents()
    build_static_pages()
    check()
    k = write()
    print(f"Built {len(PAGES)} files ({k} indexable pages) into {OUT}")


if __name__ == "__main__":
    main()
