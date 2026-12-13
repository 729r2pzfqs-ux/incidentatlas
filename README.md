# incidentatlas.org

Static site: deaths and serious incidents by place.

    python3 generate.py      # builds docs/ (GitHub Pages serves /docs on main)

- `data/nps-mortality.csv`: NPS mortality data (FOIA release, CY2007 to Feb 2026), one row per death, no names.
  Rebuild with `python3 scripts/import_nps.py <xlsx>` from https://home.nps.gov/aboutus/mortality-data.htm
- `scripts/park_states.py`: park name -> states (primary first), merges renamed units.
- `data/places.yaml`: hand-written place, incident and NPS-extra pages. Every fact needs a source in `sources`.
  Rules at the top of the file (names only for adults officially named; never in titles; no minors).
- `static/`: CSS, fonts, og image, copied as is.

The build fails on description length outside 120-160, duplicate titles or descriptions, broken internal links, or em dashes.
