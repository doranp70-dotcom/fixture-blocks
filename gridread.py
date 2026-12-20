"""Grid read: what the Match preview's results grid says about a fixture, as a number.

For a fixture H (home) v A (away), from league results only:
  * common opponents  - for every side O both teams have played, compare how each did against O. Results are turned into
                        residuals against the division's venue averages (points and goal difference above what the average
                        team gets at home / away), so a home result can be compared with an away result; a venue-matched
                        pair (both at home to O, or both away at O) counts full weight, a cross-venue pair half weight.
                        grid_common = mean over common opponents of (H residual - A residual), in points per game.
  * venue form        - H's home record v A's away record, each as a residual against the venue average (pts/game).
  * grid_edge         = 0.6 * common + 0.4 * venue, plus a small goal-difference term as a tie-breaker. Positive favours H.
  * grid_lean         = Home / Away / Neutral at +-0.35 pts/game; grey (n < 4 common opponents) stays Neutral.
  * grid_vs_odds      - how much more (or less) the grid likes the home side than the match price does, in the same units,
                        after a linear calibration of grid_edge against the market's P(home) - P(away) fitted on this
                        season's played games (as-of, no look-ahead).
A backtest over the played games (grid lean v the market favourite, by common-opponent count) is produced alongside so
the number can be judged rather than trusted.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

W_COMMON, W_VENUE, W_GD = 0.6, 0.4, 0.12
LEAN_AT = 0.35
MIN_N = 4


def _played(fx: pd.DataFrame, before=None) -> pd.DataFrame:
    p = fx[fx["hg"].notna()]
    if before is not None:
        p = p[p["kickoff"] < before]
    return p


def _venue_avgs(p: pd.DataFrame):
    if p.empty:
        return 1.5, 1.1, 0.3
    hp = np.where(p.hg > p.ag, 3, np.where(p.hg == p.ag, 1, 0)).mean()
    ap = np.where(p.ag > p.hg, 3, np.where(p.hg == p.ag, 1, 0)).mean()
    hgd = (p.hg - p.ag).mean()
    return float(hp), float(ap), float(hgd)


def _team_results(p: pd.DataFrame, team: str, avg_h, avg_a, avg_hgd):
    """{opponent: [(venue, pts_residual, gd_residual), ...]} plus venue-form residuals."""
    out, home, away = {}, [], []
    for r in p.itertuples():
        if r.home == team:
            pts = 3 if r.hg > r.ag else 1 if r.hg == r.ag else 0
            rec = ("H", pts - avg_h, (r.hg - r.ag) - avg_hgd)
            out.setdefault(r.away, []).append(rec)
            home.append(rec)
        elif r.away == team:
            pts = 3 if r.ag > r.hg else 1 if r.hg == r.ag else 0
            rec = ("A", pts - avg_a, (r.ag - r.hg) + avg_hgd)
            out.setdefault(r.home, []).append(rec)
            away.append(rec)
    return out, home, away


def grid_read(fx: pd.DataFrame, H: str, A: str, before=None) -> dict:
    p = _played(fx, before)
    avg_h, avg_a, avg_hgd = _venue_avgs(p)
    rh, hh, _ = _team_results(p, H, avg_h, avg_a, avg_hgd)
    ra, _, aa = _team_results(p, A, avg_h, avg_a, avg_hgd)
    common = sorted((set(rh) & set(ra)) - {H, A})
    pts_d, gd_d, wts, detail = [], [], [], []
    for O in common:
        best = None
        for vh, ph, gh in rh[O]:
            for va, pa, ga in ra[O]:
                w = 1.0 if vh == va else 0.5
                if best is None or w > best[0]:
                    best = (w, ph - pa, gh - ga, vh, va)
        w, dp, dg, vh, va = best
        pts_d.append(dp * w); gd_d.append(dg * w); wts.append(w)
        detail.append(dict(opp=O, w=w, d_pts=round(dp, 2), d_gd=round(dg, 2), vh=vh, va=va))
    n = len(common)
    wsum = sum(wts) or np.nan
    common_pts = float(np.sum(pts_d) / wsum) if n else np.nan
    common_gd = float(np.sum(gd_d) / wsum) if n else np.nan
    vh_pts = float(np.mean([x[1] for x in hh])) if hh else 0.0
    va_pts = float(np.mean([x[1] for x in aa])) if aa else 0.0
    vh_gd = float(np.mean([x[2] for x in hh])) if hh else 0.0
    va_gd = float(np.mean([x[2] for x in aa])) if aa else 0.0
    venue_pts, venue_gd = vh_pts - va_pts, vh_gd - va_gd
    # shrink the common-opponent part while n is small (n / (n + 3)); venue form is shrunk by games at that venue
    sh_c = n / (n + 3.0)
    sh_v = min(len(hh), len(aa)) / (min(len(hh), len(aa)) + 3.0)
    c_pts = (common_pts if n else 0.0) * sh_c
    c_gd = (common_gd if n else 0.0) * sh_c
    edge = W_COMMON * c_pts + W_VENUE * venue_pts * sh_v + W_GD * (0.5 * c_gd + 0.5 * venue_gd * sh_v)
    lean = "Neutral" if n < MIN_N else "Home" if edge >= LEAN_AT else "Away" if edge <= -LEAN_AT else "Neutral"
    return dict(grid_edge=float(edge), grid_n=n, grid_lean=lean, grid_common_pts=common_pts, grid_common_gd=common_gd,
                grid_venue_pts=venue_pts, grid_venue_gd=venue_gd, grid_home_games=len(hh), grid_away_games=len(aa),
                grid_detail=detail)


def backtest(fx: pd.DataFrame) -> pd.DataFrame:
    """One row per played match that has a market price: as-of grid read v the market and the result."""
    rows = []
    p = fx[fx["hg"].notna() & fx["cl_pH"].notna()]
    for r in p.itertuples():
        g = grid_read(fx, r.home, r.away, before=r.kickoff)
        res = "H" if r.hg > r.ag else "A" if r.ag > r.hg else "D"
        mkt_fav = "H" if r.cl_pH > r.cl_pA else "A"
        rows.append(dict(div=r.div, match_id=r.match_id, kickoff=r.kickoff, home=r.home, away=r.away, result=res,
                         grid_edge=g["grid_edge"], grid_n=g["grid_n"], grid_lean=g["grid_lean"],
                         mkt_gap=float(r.cl_pH - r.cl_pA), mkt_fav=mkt_fav,
                         grid_hit=(g["grid_lean"][0] == res) if g["grid_lean"] != "Neutral" else np.nan,
                         mkt_hit=(mkt_fav == res)))
    return pd.DataFrame(rows)


def calibrate(bt: pd.DataFrame):
    """Least-squares fit of the market's P(home)-P(away) on grid_edge, on matches with enough common opponents."""
    d = bt[(bt["grid_n"] >= MIN_N)] if not bt.empty else bt
    if len(d) < 30:
        return 0.0, 0.55   # prior: 1 pt/game of grid edge ~ 0.55 of probability gap
    x, y = d["grid_edge"].to_numpy(), d["mkt_gap"].to_numpy()
    b, a = np.polyfit(x, y, 1)
    return float(a), float(b)


def summarise_backtest(bt: pd.DataFrame) -> pd.DataFrame:
    if bt.empty:
        return pd.DataFrame()
    out = []
    for lo, hi, lab in ((0, 3, "n<4 (grey)"), (4, 7, "n 4-7"), (8, 11, "n 8-11"), (12, 99, "n 12+")):
        d = bt[(bt.grid_n >= lo) & (bt.grid_n <= hi)]
        dl = d[d.grid_lean != "Neutral"]
        out.append(dict(band=lab, matches=len(d), with_lean=len(dl),
                        grid_hit_rate=float(dl.grid_hit.mean()) if len(dl) else np.nan,
                        mkt_fav_hit_rate_same=float(dl.mkt_hit.mean()) if len(dl) else np.nan,
                        agree=int(((dl.grid_lean.str[0]) == dl.mkt_fav).sum()) if len(dl) else 0))
    return pd.DataFrame(out)


def grid_for_upcoming(div: str, fx: pd.DataFrame, a: float, b: float, today=None) -> pd.DataFrame:
    today = today or pd.Timestamp.now().normalize()
    up = fx[fx["hg"].isna() & (fx["kickoff"] >= today - pd.Timedelta(hours=6))]
    rows = []
    for r in up.itertuples():
        g = grid_read(fx, r.home, r.away)
        mkt_pH = r.cl_pH if not pd.isna(r.cl_pH) else r.mkt_pH
        mkt_pA = r.cl_pA if not pd.isna(r.cl_pA) else r.mkt_pA
        gap = float(mkt_pH - mkt_pA)
        # the grid's implied gap, in market units, minus the market's own gap; back to pts/game units via b
        vs = ((a + b * g["grid_edge"]) - gap) / b if b else np.nan
        rows.append(dict(div=div, match_id=r.match_id, round=int(r.round), kickoff=r.kickoff, home=r.home, away=r.away,
                         grid_edge=g["grid_edge"], grid_n=g["grid_n"], grid_lean=g["grid_lean"],
                         grid_common_pts=g["grid_common_pts"], grid_common_gd=g["grid_common_gd"],
                         grid_venue_pts=g["grid_venue_pts"], grid_venue_gd=g["grid_venue_gd"],
                         grid_home_games=g["grid_home_games"], grid_away_games=g["grid_away_games"],
                         grid_mkt_gap=gap, grid_vs_odds=float(vs) if g["grid_n"] >= MIN_N else np.nan,
                         grid_detail=g["grid_detail"]))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["grid_abs"] = df["grid_edge"].abs()
    df["grid_rank_week"] = np.nan
    # rank within each game week (fixtures of the same round): 1 = clearest edge
    for rnd, idx in df.groupby("round").groups.items():
        sub = df.loc[idx]
        df.loc[idx, "grid_rank_week"] = sub["grid_abs"].rank(ascending=False, method="first")
    df["grid_rank_week"] = df["grid_rank_week"].astype(int)
    return df.drop(columns="grid_abs")
