"""Copy the files the GitHub Action downloaded into sources/ into inbox/ in the formats ingest.py expects.

    python stage_sources.py          # then: python ingest.py && python build.py

sources/matchodds_E0.csv .. E3.csv, matchodds_upcoming.csv  -> inbox/matchodds_<div>.txt, inbox/matchodds_upcoming.txt (verbatim)
sources/fixtures_E0.csv .. E3.csv (fixturedownload CSV export) -> inbox/fixtures_<div>.txt as "round, dd/mm/yyyy HH:MM, home, away, result"
A match-odds file is only staged when it has at least as many rows as the data/ file it would replace (ingest REPLACES
those columns), so a failed or truncated download can never roll the data back.
"""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC, INBOX, DATA = ROOT / "sources", ROOT / "inbox", ROOT / "data"
DIVS = ["E0", "E1", "E2", "E3"]


def rows_in(p: Path) -> int:
    return max(0, sum(1 for line in p.read_text(errors="replace").splitlines() if line.strip()) - 1) if p.exists() else 0


def main():
    INBOX.mkdir(exist_ok=True)
    if not SRC.exists():
        print("no sources/ folder - nothing to stage")
        return
    stamp = (SRC / "fetched_at.txt").read_text().strip() if (SRC / "fetched_at.txt").exists() else "unknown"
    print(f"sources fetched at {stamp}")
    for div in DIVS:
        s = SRC / f"matchodds_{div}.csv"
        if s.exists():
            have, new = rows_in(DATA / f"matchodds_{div}.csv"), rows_in(s)
            if new >= have:
                shutil.copy(s, INBOX / f"matchodds_{div}.txt")
                print(f"{div}: match odds staged ({new} rows, data/ had {have})")
            else:
                print(f"{div}: match odds NOT staged - source has {new} rows, data/ has {have} (truncated download?)")
    s = SRC / "matchodds_upcoming.csv"
    if s.exists() and rows_in(s) > 0:
        shutil.copy(s, INBOX / "matchodds_upcoming.txt")
        print(f"upcoming match odds staged ({rows_in(s)} rows)")
    for div in DIVS:
        s = SRC / f"fixtures_{div}.csv"
        if not s.exists():
            continue
        out = []
        with s.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rnd = (r.get("Round Number") or "").strip()
                date = (r.get("Date") or "").strip()
                home = (r.get("Home Team") or "").strip()
                away = (r.get("Away Team") or "").strip()
                res = (r.get("Result") or "").strip() or "-"
                if rnd and date and home and away:
                    out.append(f"{rnd}, {date}, {home}, {away}, {res}")
        if out:
            (INBOX / f"fixtures_{div}.txt").write_text("\n".join(out) + "\n")
            print(f"{div}: fixtures staged ({len(out)} rows)")


if __name__ == "__main__":
    main()
