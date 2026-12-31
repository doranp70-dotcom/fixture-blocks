"""Fixture load: games played and distance travelled in the last 10 / 20 / 30 days, all competitions.

Inputs
  data/fixtures_<div>.csv     league games (authoritative for league results and dates)
  data/allcomp_games.csv      every competition, from StatsHub's team performance rows (ingest.py merges
                              inbox/allcomp/<div>.json): team, date, competition, home, away, venue, match_id
  data/stadiums.csv           team, ground, lat, lon, tier ("92" = the four divisions, "other" = cup/European venues)

A team's game list = its played league fixtures (from data/) + its non-league games from allcomp_games
(league rows there are ignored, so a StatsHub lag never hides a league game we already hold).
Distance = great-circle km, one way, from the team's own ground to the ground where each away game was played
(neutral venues count as away when the venue is known). An away game at a ground we have no coordinates for is
counted in the games total and flagged in km_unknown.
"""
from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

import pandas as pd

from names import canon

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LEAGUES = {"Premier League", "Championship", "League One", "League Two"}
WINDOWS = (10, 20, 30)


def haversine(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _key(name):
    try:
        return canon(name)
    except KeyError:
        return name.strip()


def load_stadiums():
    f = DATA / "stadiums.csv"
    if not f.exists():
        return {}
    df = pd.read_csv(f)
    return {_key(r.team): (float(r.lat), float(r.lon), r.ground) for r in df.itertuples()}


def load_allcomp():
    f = DATA / "allcomp_games.csv"
    if not f.exists():
        return pd.DataFrame(columns=["team", "date", "competition", "home", "away", "venue", "match_id"])
    df = pd.read_csv(f)
    df["date"] = pd.to_datetime(df["date"])
    return df


def team_games(div, fx, allcomp):
    """{team(canon): DataFrame(date, competition, opponent, venue)} for every team in the division."""
    out = {}
    played = fx[fx["hg"].notna()] if "hg" in fx.columns else fx[fx["result"] != "-"]
    teams = sorted(set(fx["home"]) | set(fx["away"]))
    for t in teams:
        k = _key(t)
        rows = []
        for m in played[played["home"] == t].itertuples():
            rows.append(dict(date=pd.Timestamp(m.kickoff).normalize(), competition="League", opponent=_key(m.away), venue="home"))
        for m in played[played["away"] == t].itertuples():
            rows.append(dict(date=pd.Timestamp(m.kickoff).normalize(), competition="League", opponent=_key(m.home), venue="away"))
        ac = allcomp[(allcomp["team"] == k) & (~allcomp["competition"].isin(LEAGUES))]
        for m in ac.itertuples():
            opp = _key(m.away) if m.venue == "home" else _key(m.home)
            rows.append(dict(date=pd.Timestamp(m.date).normalize(), competition=m.competition, opponent=opp, venue=m.venue))
        df = pd.DataFrame(rows, columns=["date", "competition", "opponent", "venue"])
        out[k] = df.drop_duplicates(["date", "opponent"]).sort_values("date").reset_index(drop=True)
    return out


def window_load(games: pd.DataFrame, team_key: str, asof, stadiums, windows=WINDOWS):
    """Games and km in the `windows` days strictly before `asof` (so a kick-off's own day is excluded)."""
    asof = pd.Timestamp(asof).normalize()
    res = {}
    home = stadiums.get(team_key)
    for w in windows:
        g = games[(games["date"] < asof) & (games["date"] >= asof - pd.Timedelta(days=w))]
        km, unknown, cups = 0.0, 0, 0
        for r in g.itertuples():
            if r.competition != "League":
                cups += 1
            if r.venue in ("away", "neutral"):
                dest = stadiums.get(r.opponent)
                if home and dest:
                    km += haversine(home[0], home[1], dest[0], dest[1])
                else:
                    unknown += 1
        res[f"g{w}"] = int(len(g))
        res[f"cup{w}"] = cups
        res[f"km{w}"] = round(km) if home else None
        res[f"kmunk{w}"] = unknown
    return res


def trip_km(home_team, away_team, stadiums):
    h, a = stadiums.get(_key(home_team)), stadiums.get(_key(away_team))
    if not h or not a:
        return None
    return round(haversine(a[0], a[1], h[0], h[1]))


def days_since_last(games: pd.DataFrame, asof):
    asof = pd.Timestamp(asof).normalize()
    prev = games[games["date"] < asof]
    if prev.empty:
        return None
    return int((asof - prev["date"].max()).days)


def recent_list(games: pd.DataFrame, asof, days=30):
    """Compact text of the games in the last `days` days, newest first: '29 Dec @Stoke (L)' style."""
    asof = pd.Timestamp(asof).normalize()
    g = games[(games["date"] < asof) & (games["date"] >= asof - pd.Timedelta(days=days))].sort_values("date", ascending=False)
    parts = []
    for r in g.itertuples():
        tag = "" if r.competition == "League" else f" ({r.competition.replace('EFL Trophy, ', 'EFL Trophy ').replace('UEFA ', '')})"
        parts.append(f"{r.date.strftime('%-d %b')} {'v' if r.venue == 'home' else '@'} {r.opponent}{tag}")
    return "; ".join(parts)


def division_load(div, fx, asof=None):
    """Per-team load as of `asof` (default today) -> DataFrame(team, g10, g20, g30, cup10.., km10.., kmunk.., days_rest, recent)."""
    asof = pd.Timestamp(asof or datetime.now().date())
    stadiums = load_stadiums()
    allcomp = load_allcomp()
    tg = team_games(div, fx, allcomp)
    rows = []
    for t in sorted(set(fx["home"]) | set(fx["away"])):
        k = _key(t)
        r = dict(team=t, asof=asof.strftime("%Y-%m-%d"))
        r.update(window_load(tg[k], k, asof, stadiums))
        r["days_rest"] = days_since_last(tg[k], asof)
        r["recent"] = recent_list(tg[k], asof)
        r["ground_known"] = k in stadiums
        rows.append(r)
    return pd.DataFrame(rows), tg, stadiums


def fixture_load(div, fx, week: pd.DataFrame, tg, stadiums):
    """Add home_/away_ load columns (as of each kick-off) and the away side's trip in km to a this-week table."""
    if week.empty:
        return week
    week = week.copy()
    for side in ("home", "away"):
        for w in WINDOWS:
            week[f"{side}_g{w}"] = 0
            week[f"{side}_km{w}"] = None
        week[f"{side}_rest"] = None
    week["trip_km"] = None
    week["load_gap"] = None
    for i, m in week.iterrows():
        for side, team in (("home", m.home), ("away", m.away)):
            k = _key(team)
            wl = window_load(tg[k], k, m.kickoff, stadiums)
            for w in WINDOWS:
                week.at[i, f"{side}_g{w}"] = wl[f"g{w}"]
                week.at[i, f"{side}_km{w}"] = wl[f"km{w}"]
            week.at[i, f"{side}_rest"] = days_since_last(tg[k], m.kickoff)
        week.at[i, "trip_km"] = trip_km(m.home, m.away, stadiums)
        week.at[i, "load_gap"] = int(week.at[i, "away_g20"]) - int(week.at[i, "home_g20"])
    return week
