"""List played matches that still need StatsHub goal events (for the refresh session's StatsHub step).

    python goals_todo.py            # per division: matches with no events yet, with their StatsHub match ids where known
    python goals_todo.py --json     # the same as JSON (list of {div, match_id, statshub_id, date, home, away})

A match with has_events=0 in data/goal_matches_<div>.csv was listed by StatsHub but its events were not fetched
(usually the 200-lookups-a-day allowance). A played fixture with no row at all has not been seen by StatsHub yet:
find it with getCompetitionRound (its round number is in data/fixtures_<div>.csv).
"""
import json
import sys
from pathlib import Path

import pandas as pd

from names import canon

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DIVS = ["E0", "E1", "E2", "E3"]


def fix_id(div, home, away):
    slug = lambda t: "".join(ch for ch in canon(t) if ch.isalnum())[:8]
    return f"{div}-{slug(home)}-{slug(away)}"


def todo():
    out = []
    for div in DIVS:
        fx = pd.read_csv(DATA / f"fixtures_{div}.csv")
        mf = DATA / f"goal_matches_{div}.csv"
        gm = pd.read_csv(mf) if mf.exists() else pd.DataFrame(columns=["match_id", "statshub_id", "has_events"])
        have = {r.match_id: r for r in gm.itertuples()}
        for r in fx.itertuples():
            if str(r.result).strip() == "-":
                continue
            fid = fix_id(div, r.home, r.away)
            g = have.get(fid)
            if g is not None and int(g.has_events) == 1:
                continue
            out.append(dict(div=div, match_id=fid, statshub_id=(g.statshub_id if g is not None and isinstance(g.statshub_id, str) else None),
                            round=int(r.round), date=r.date, home=canon(r.home), away=canon(r.away), result=r.result))
    return out


if __name__ == "__main__":
    rows = todo()
    if "--json" in sys.argv:
        print(json.dumps(rows, indent=1))
    else:
        for div in DIVS:
            rs = [r for r in rows if r["div"] == div]
            print(f"{div}: {len(rs)} matches need events")
            for r in rs:
                print(f"  r{r['round']:02d} {r['date'][:10]} {r['home']} v {r['away']} {r['result']}  id={r['statshub_id'] or '(not seen by StatsHub yet)'}")
        print(f"total {len(rows)}")
