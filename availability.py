"""Availability-weighted strength (NEXT_CHUNKS (C)) - data model, loaders and the index. No StatsHub calls live here.

Files (written by a refresh/backfill session from StatsHub, read by build.py):

data/players_<div>.csv      one row per player per club, season to date (refreshed monthly or when lineups change)
    team, player, player_id, position (GK|DEF|MID|FWD), apps, starts, minutes, goals, assists, xg, xa, shots,
    tackles, interceptions, blocks, clearances, possession_won, aerials_won, saves, rating, as_of
    Columns that StatsHub does not expose are left blank; shares below use whatever is present.

data/team_news_<div>.csv    one row per absent (or doubtful) player per upcoming fixture, from getTeamNews
    match_id, team, player, player_id, status (out|doubtful|suspended), reason, expected_return, as_of

Derived here:
  contribution(div)   -> per player: share of the club's minutes, attack share (xG+xA, falling back to G+A, then shots)
                         and defence share (tackles+interceptions+blocks+possession_won+aerials, GK: saves),
                         each as a fraction of the club total; position-weighted so a FWD's defence share counts
                         less than a DEF's.
  availability(div, fixtures) -> per upcoming fixture and side: minutes_missing, attack_missing, defence_missing,
                         named absentees (out = full weight, doubtful = 0.5), n_absent.
  adjust_strength(att, deff, idx, damping=0.5) -> attack/defence multipliers for the model (NOT wired into the rating
                         yet - backtest first, see NEXT_CHUNKS (C) step 4).

Run `python availability.py` to validate whatever files exist and print the current index.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DIVS = ["E0", "E1", "E2", "E3"]

PLAYER_COLS = ["team", "player", "player_id", "position", "apps", "starts", "minutes", "goals", "assists", "xg", "xa", "shots",
               "tackles", "interceptions", "blocks", "clearances", "possession_won", "aerials_won", "saves", "rating", "as_of"]
NEWS_COLS = ["match_id", "team", "player", "player_id", "status", "reason", "expected_return", "as_of"]
POS_DEF_WEIGHT = {"GK": 1.0, "DEF": 1.0, "MID": 0.7, "FWD": 0.3}
POS_ATT_WEIGHT = {"GK": 0.0, "DEF": 0.4, "MID": 0.8, "FWD": 1.0}
STATUS_WEIGHT = {"out": 1.0, "suspended": 1.0, "doubtful": 0.5}


def load_players(div: str) -> pd.DataFrame:
    p = DATA / f"players_{div}.csv"
    if not p.exists():
        return pd.DataFrame(columns=PLAYER_COLS)
    df = pd.read_csv(p)
    for c in PLAYER_COLS:
        if c not in df.columns:
            df[c] = np.nan
    return df[PLAYER_COLS]


def load_team_news(div: str) -> pd.DataFrame:
    p = DATA / f"team_news_{div}.csv"
    if not p.exists():
        return pd.DataFrame(columns=NEWS_COLS)
    df = pd.read_csv(p)
    for c in NEWS_COLS:
        if c not in df.columns:
            df[c] = np.nan
    return df[NEWS_COLS]


def _num(s):
    return pd.to_numeric(s, errors="coerce").fillna(0.0)


def contribution(div: str) -> pd.DataFrame:
    """Per-player shares of the club's season output. Empty frame when players_<div>.csv is missing."""
    pl = load_players(div)
    if pl.empty:
        return pl
    pl = pl.copy()
    pl["position"] = pl["position"].fillna("MID").str.upper().str[:3]
    minutes = _num(pl["minutes"])
    # attack: xG+xA where present, else goals+assists, else shots
    xg, xa, g, a, sh = (_num(pl[c]) for c in ("xg", "xa", "goals", "assists", "shots"))
    att_raw = np.where((xg + xa) > 0, xg + xa, np.where((g + a) > 0, (g + a) * 1.0, sh * 0.1))
    att_raw = att_raw * pl["position"].map(POS_ATT_WEIGHT).fillna(0.8).to_numpy()
    # defence: tackles + interceptions + blocks + possession won + aerials; keepers by saves
    d = sum(_num(pl[c]) for c in ("tackles", "interceptions", "blocks", "possession_won", "aerials_won"))
    d = np.where(pl["position"] == "GK", _num(pl["saves"]) * 1.5, d)
    def_raw = d * pl["position"].map(POS_DEF_WEIGHT).fillna(0.7).to_numpy()
    pl["att_raw"], pl["def_raw"], pl["min"] = att_raw, def_raw, minutes
    for col, raw in (("minutes_share", "min"), ("attack_share", "att_raw"), ("defence_share", "def_raw")):
        tot = pl.groupby("team")[raw].transform("sum").replace(0, np.nan)
        pl[col] = (pl[raw] / tot).fillna(0.0)
    pl["div"] = div
    return pl[["div", "team", "player", "player_id", "position", "apps", "starts", "minutes", "minutes_share", "attack_share", "defence_share", "as_of"]]


def availability(div: str, fixtures: pd.DataFrame) -> pd.DataFrame:
    """Per upcoming fixture and side: what the absentees take with them. Needs players_<div>.csv and team_news_<div>.csv."""
    con = contribution(div)
    news = load_team_news(div)
    if con.empty or news.empty or fixtures.empty:
        return pd.DataFrame()
    up = fixtures[fixtures["hg"].isna()][["match_id", "kickoff", "home", "away"]]
    key = con.set_index(["team", "player"])
    rows = []
    for m in up.itertuples():
        for side, team in (("home", m.home), ("away", m.away)):
            n = news[(news.match_id == m.match_id) & (news.team == team)]
            if n.empty:
                rows.append(dict(div=div, match_id=m.match_id, kickoff=m.kickoff, team=team, side=side, n_absent=0,
                                 minutes_missing=0.0, attack_missing=0.0, defence_missing=0.0, absentees="", as_of=None))
                continue
            mm = am = dm = 0.0
            names = []
            for r in n.itertuples():
                w = STATUS_WEIGHT.get(str(r.status).lower(), 1.0)
                if (team, r.player) in key.index:
                    c = key.loc[(team, r.player)]
                    if isinstance(c, pd.DataFrame):
                        c = c.iloc[0]
                    mm += w * float(c.minutes_share); am += w * float(c.attack_share); dm += w * float(c.defence_share)
                    names.append(f"{r.player} ({r.status}, {int(round(100 * c.minutes_share))}% mins)")
                else:
                    names.append(f"{r.player} ({r.status}, no season data)")
            rows.append(dict(div=div, match_id=m.match_id, kickoff=m.kickoff, team=team, side=side, n_absent=len(n),
                             minutes_missing=mm, attack_missing=am, defence_missing=dm, absentees="; ".join(names), as_of=n.as_of.max()))
    return pd.DataFrame(rows)


def adjust_strength(att: float, deff: float, idx: dict, damping: float = 0.5):
    """Multipliers for a side's attack and defence given its availability row. Damped because a replacement plays.
    Returns (att_mult, def_mult) with def_mult > 1 meaning more goals conceded. Not wired into the model yet."""
    am = 1.0 - damping * float(idx.get("attack_missing", 0.0))
    dm = 1.0 + damping * float(idx.get("defence_missing", 0.0))
    return max(0.5, am), min(1.6, dm)


def write_templates():
    """Create empty, header-only CSVs so a fetch session knows exactly what to fill."""
    for div in DIVS:
        for name, cols in ((f"players_{div}.csv", PLAYER_COLS), (f"team_news_{div}.csv", NEWS_COLS)):
            p = DATA / name
            if not p.exists():
                pd.DataFrame(columns=cols).to_csv(p, index=False)
                print("created", p.name)


if __name__ == "__main__":
    import sys
    if "--templates" in sys.argv:
        write_templates()
    from model import load_fixtures
    for div in DIVS:
        con = contribution(div)
        if con.empty:
            print(f"{div}: no players file yet")
            continue
        print(f"{div}: {len(con)} players, {con.team.nunique()} clubs, as of {con.as_of.dropna().max()}")
        av = availability(div, load_fixtures(div))
        if not av.empty:
            print(av[av.n_absent > 0].sort_values("attack_missing", ascending=False).head(10).to_string(index=False))
