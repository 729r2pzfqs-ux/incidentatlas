#!/usr/bin/env python3
"""Convert the NPS mortality spreadsheet (FOIA release) into data/nps-mortality.csv.

    python3 scripts/import_nps.py path/to/NPS-Mortality-Data-CY2007-to-CY2026-Released.xlsx

Source: https://home.nps.gov/aboutus/mortality-data.htm
The CSV keeps one row per death without the NPS record id. Park names are
canonicalised with scripts/park_states.py (renamed units merged).
"""
import csv
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from park_states import ALIASES, SKIP, STATES  # noqa: E402

OUT = Path(__file__).parent.parent / "data" / "nps-mortality.csv"


def clean(v):
    s = "" if pd.isna(v) else str(v).strip()
    return s


def main(path):
    df = pd.read_excel(path, sheet_name=1)
    df.columns = ["id", "date", "park", "cause", "group", "intent", "outcome", "sex", "age", "activity"]
    rows, unknown = [], set()
    for r in df.itertuples():
        park = ALIASES.get(clean(r.park), clean(r.park))
        if park in SKIP:
            continue
        if park not in STATES:
            unknown.add(park)
            continue
        act = clean(r.activity)
        if act.lower() == "illegal activity":
            act = "Illegal activity"
        rows.append({
            "date": pd.Timestamp(r.date).date().isoformat(),
            "park": park,
            "cause": clean(r.group),
            "intent": clean(r.intent),
            "sex": clean(r.sex),
            "age": clean(r.age),
            "activity": act,
        })
    if unknown:
        sys.exit("parks missing from park_states.py: " + ", ".join(sorted(unknown)))
    rows.sort(key=lambda x: (x["date"], x["park"]))
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
