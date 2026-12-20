"""Game-state layer, tier 1: what each team does when leading, level and trailing, from goal minutes alone.

Input: data/goals_<div>.csv (one row per goal: match_id, side, minute, stoppage) and data/goal_matches_<div>.csv
(has_events = 1 marks a match whose goals are complete; 0-0 games have events and no goal rows).
Only covered matches are used, so every percentage says how many games it rests on.

Per team and scope (all / home / away):
  games            covered league games
  min_lead/level/trail   share of playing time spent leading / level / trailing (90-minute clock; a goal at 90+3 is at 90)
  led_games, led_pts     games in which the team led at some point, and the points taken from them
  pts_dropped      3 * led_games - led_pts  (points dropped from winning positions)
  lead_held        share of led_games that ended in a win
  trailed_games, trailed_pts   games in which the team trailed at some point, and the points taken from them
  comeback         share of trailed_games that did not end in defeat
  first_games, first_pts       games in which the team scored first, points from them (first_ppg)
  conceded_first_games, conceded_first_pts (conceded_first_ppg)
  ht_lead_pts / ht_lead_games, ht_level_..., ht_trail_...   points by half-time state
  late_gf, late_ga   goals for / against from the 76th minute (stoppage included)
  late_swing       points at full time minus points the 75th-minute scoreline would have given, summed (positive = gains late)
  level_pts_ppg    points per game in games that were level at 75'
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LATE_FROM = 76


def _pts(gf, ga):
    return 3 if gf > ga else 1 if gf == ga else 0


def _game_record(goals, team_is_home):
    """goals: list of (t, side) sorted by time, t in [0, 90]. Returns the per-game facts for the team."""
    lead = level = trail = 0.0
    gf = ga = 0
    t_prev = 0.0
    led = trailed = False
    first = None
    ht_gf = ht_ga = None
    g75 = None
    late_gf = late_ga = 0
    for t, side in goals + [(90.0, None)]:
        d = gf - ga
        dt = max(0.0, t - t_prev)
        if d > 0:
            lead += dt
        elif d < 0:
            trail += dt
        else:
            level += dt
        if ht_gf is None and t > 45.0:
            ht_gf, ht_ga = gf, ga
        if g75 is None and t > 75.0:
            g75 = (gf, ga)
        if side is None:
            break
        mine = (side == "home") == team_is_home
        if mine:
            gf += 1
            if t >= LATE_FROM:
                late_gf += 1
        else:
            ga += 1
            if t >= LATE_FROM:
                late_ga += 1
        if first is None:
            first = "for" if mine else "against"
        if gf > ga:
            led = True
        if ga > gf:
            trailed = True
        t_prev = t
    if ht_gf is None:
        ht_gf, ht_ga = gf, ga
    if g75 is None:
        g75 = (gf, ga)
    pts = _pts(gf, ga)
    return dict(gf=gf, ga=ga, pts=pts, lead=lead, level=level, trail=trail, led=led, trailed=trailed, first=first,
                ht=np.sign(ht_gf - ht_ga), pts75=_pts(*g75), late_gf=late_gf, late_ga=late_ga, level75=(g75[0] == g75[1]))


def team_game_state(div: str) -> pd.DataFrame:
    mf, ef = DATA / f"goal_matches_{div}.csv", DATA / f"goals_{div}.csv"
    if not mf.exists():
        return pd.DataFrame()
    gm = pd.read_csv(mf)
    gm = gm[gm["has_events"] == 1]
    ge = pd.read_csv(ef) if ef.exists() else pd.DataFrame(columns=["match_id", "side", "minute", "stoppage"])
    by_match = {}
    for r in ge.itertuples():
        t = min(90.0, float(r.minute) + float(r.stoppage) / 60.0) if int(r.minute) < 90 else 90.0
        # a goal in first-half stoppage (45+x) stays before the 46th minute
        if int(r.minute) == 45 and int(r.stoppage) > 0:
            t = 45.0 + min(float(r.stoppage), 15) / 60.0 * 0.99
        by_match.setdefault(r.match_id, []).append((t, r.side, int(r.minute), int(r.stoppage)))
    recs = []
    for m in gm.itertuples():
        goals = sorted(by_match.get(m.match_id, []), key=lambda x: (x[2], x[3]))
        goals = [(g[0], g[1]) for g in goals]
        for team, is_home in ((m.home, True), (m.away, False)):
            rec = _game_record(goals, is_home)
            rec.update(div=div, team=team, match_id=m.match_id, venue="H" if is_home else "A", date=m.date)
            recs.append(rec)
    if not recs:
        return pd.DataFrame()
    g = pd.DataFrame(recs)
    out = []
    for scope in ("all", "home", "away"):
        sub = g if scope == "all" else g[g.venue == ("H" if scope == "home" else "A")]
        for team, d in sub.groupby("team"):
            n = len(d)
            tot = (d.lead + d.level + d.trail).sum() or 1.0
            led, tr = d[d.led], d[d.trailed]
            fst, cf = d[d["first"] == "for"], d[d["first"] == "against"]
            htl, hte, htt = d[d.ht > 0], d[d.ht == 0], d[d.ht < 0]
            lv = d[d.level75]
            out.append(dict(
                div=div, team=team, scope=scope, games=n, pts=int(d.pts.sum()),
                min_lead=float(d.lead.sum() / tot), min_level=float(d.level.sum() / tot), min_trail=float(d.trail.sum() / tot),
                led_games=len(led), led_pts=int(led.pts.sum()), pts_dropped=int(3 * len(led) - led.pts.sum()),
                lead_held=float((led.pts == 3).mean()) if len(led) else np.nan,
                trailed_games=len(tr), trailed_pts=int(tr.pts.sum()),
                comeback=float((tr.pts > 0).mean()) if len(tr) else np.nan,
                first_games=len(fst), first_pts=int(fst.pts.sum()), first_ppg=float(fst.pts.mean()) if len(fst) else np.nan,
                conceded_first_games=len(cf), conceded_first_pts=int(cf.pts.sum()), conceded_first_ppg=float(cf.pts.mean()) if len(cf) else np.nan,
                ht_lead_games=len(htl), ht_lead_ppg=float(htl.pts.mean()) if len(htl) else np.nan,
                ht_level_games=len(hte), ht_level_ppg=float(hte.pts.mean()) if len(hte) else np.nan,
                ht_trail_games=len(htt), ht_trail_ppg=float(htt.pts.mean()) if len(htt) else np.nan,
                late_gf=int(d.late_gf.sum()), late_ga=int(d.late_ga.sum()),
                late_swing=int((d.pts - d.pts75).sum()),
                level75_games=len(lv), level75_ppg=float(lv.pts.mean()) if len(lv) else np.nan,
            ))
    return pd.DataFrame(out)


def all_divisions(divs=("E0", "E1", "E2", "E3")) -> pd.DataFrame:
    frames = [team_game_state(d) for d in divs]
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


if __name__ == "__main__":
    df = all_divisions()
    a = df[df.scope == "all"].sort_values(["div", "pts_dropped"], ascending=[True, False])
    print(a[["div", "team", "games", "min_lead", "min_trail", "led_games", "pts_dropped", "lead_held", "trailed_games", "trailed_pts", "comeback", "late_gf", "late_ga", "late_swing"]].round(2).to_string(index=False))
