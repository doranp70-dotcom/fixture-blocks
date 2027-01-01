"""Fixture-load effects: backtest this season's games against each side's load (games, travel, rest) and
bake the shrunk, capped effects into the match model.

Backtest (refit on every build, on every played league game with a market expectation):
  result   home win ~ logit(market P(home)) + gap10 + restgap + kmgap        (logistic, offset = market)
           gap10   = away games in last 10 days - home games in last 10 days
           restgap = away rest days - home rest days (rest capped at 10)
           kmgap   = (away km in last 20 days - home km in last 20 days) / 100
  goals    own goals ~ log(market expected goals) + own_km20 + own_short      (Poisson, offset = market)
           own_km20 = own km travelled in the last 20 days / 100; own_short = 1 if 3 days' rest or fewer

Applied with SHRINK (half the fitted coefficient, because the fits are in-sample and only moderately
significant) and capped, so a single game can move the home-win logit by at most CAP_LOGIT and a side's
expected goals by at most CAP_GOALS either way. Coefficients whose p-value is above P_MAX are not applied.
Everything is written to out/load_effects.json so the dashboard can show what was fitted and what is applied.
"""
from __future__ import annotations

import json
import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import load as _load

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
SHRINK = 0.5
P_MAX = 0.15
CAP_LOGIT = 0.5
CAP_GOALS = 0.10
REST_CAP = 10


def side_load(tg, stadiums, team, kickoff):
    k = _load._key(team)
    wl = _load.window_load(tg[k], k, kickoff, stadiums)
    rest = _load.days_since_last(tg[k], kickoff)
    return dict(g10=wl["g10"], g20=wl["g20"], g30=wl["g30"], km10=wl["km10"], km20=wl["km20"], km30=wl["km30"],
                rest=rest if rest is not None else REST_CAP)


def build_history(results):
    """One row per played league game, both sides' load as of kick-off, with the market expectation."""
    rows = []
    for d, r in results.items():
        if d.startswith("_") or "load_tg" not in r:
            continue
        tg, stad = r["load_tg"], r["stadiums"]
        fx = r["fixtures"]
        for m in fx[fx["hg"].notna()].itertuples():
            row = dict(div=d, match_id=m.match_id, kickoff=m.kickoff, home=m.home, away=m.away, hg=m.hg, ag=m.ag,
                       hxg=getattr(m, "home_xg", np.nan), axg=getattr(m, "away_xg", np.nan),
                       exp_h=m.mkt_exp_goals_home, exp_a=m.mkt_exp_goals_away,
                       pH=(m.cl_pH if not pd.isna(m.cl_pH) else m.mkt_pH), pA=(m.cl_pA if not pd.isna(m.cl_pA) else m.mkt_pA), pts_h=m.pts_home)
            for side, team in (("h", m.home), ("a", m.away)):
                for k, v in side_load(tg, stad, team, m.kickoff).items():
                    row[f"{side}_{k}"] = v
            rows.append(row)
    return pd.DataFrame(rows)


def _glm(formula, data, family, offset):
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return smf.glm(formula, data=data, family=family, offset=offset).fit()


def fit(history: pd.DataFrame):
    import statsmodels.api as sm
    eff = {"n_games": int(len(history)), "shrink": SHRINK, "p_max": P_MAX, "cap_logit": CAP_LOGIT, "cap_goals": CAP_GOALS, "result": {}, "goals": {}}
    h = history.dropna(subset=["pH", "pA", "h_rest", "a_rest"]).copy()
    h = h[(h.pH > 0) & (h.pH < 1)]
    if len(h) >= 200:
        h["hw"] = (h.hg > h.ag).astype(int)
        h["gap10"] = h.a_g10 - h.h_g10
        h["restgap"] = h.a_rest.clip(upper=REST_CAP) - h.h_rest.clip(upper=REST_CAP)
        h["kmgap"] = (h.a_km20.fillna(0) - h.h_km20.fillna(0)) / 100
        m = _glm("hw ~ gap10 + restgap + kmgap", h, sm.families.Binomial(), np.log(h.pH / (1 - h.pH)))
        for k in ("gap10", "restgap", "kmgap"):
            eff["result"][k] = dict(coef=float(m.params[k]), se=float(m.bse[k]), p=float(m.pvalues[k]),
                                    applied=float(m.params[k] * SHRINK) if m.pvalues[k] <= P_MAX else 0.0)
        eff["result"]["n"] = int(len(h))
    # goals per side
    rows = []
    for m in history.itertuples():
        for own, goals, exp in (("h", m.hg, m.exp_h), ("a", m.ag, m.exp_a)):
            rows.append(dict(goals=goals, exp=exp, km20=(getattr(m, f"{own}_km20") or 0) / 100, short=int((getattr(m, f"{own}_rest") or REST_CAP) <= 3)))
    s = pd.DataFrame(rows).dropna()
    s = s[s.exp > 0]
    if len(s) >= 400:
        m = _glm("goals ~ km20 + short", s, sm.families.Poisson(), np.log(s.exp))
        for k in ("km20", "short"):
            eff["goals"][k] = dict(coef=float(m.params[k]), se=float(m.bse[k]), p=float(m.pvalues[k]),
                                   applied=float(m.params[k] * SHRINK) if m.pvalues[k] <= P_MAX else 0.0)
        eff["goals"]["n"] = int(len(s))
    return eff


def result_shift(eff, hl, al):
    """Logit shift to the home side's win chance from the two sides' load (positive = favours home)."""
    r = eff.get("result", {})
    if not r:
        return 0.0
    gap10 = al["g10"] - hl["g10"]
    restgap = min(al["rest"], REST_CAP) - min(hl["rest"], REST_CAP)
    kmgap = ((al["km20"] or 0) - (hl["km20"] or 0)) / 100
    s = r.get("gap10", {}).get("applied", 0) * gap10 + r.get("restgap", {}).get("applied", 0) * restgap + r.get("kmgap", {}).get("applied", 0) * kmgap
    return float(np.clip(s, -CAP_LOGIT, CAP_LOGIT))


def adjust_1x2(pH, pD, pA, shift):
    """Move the home and away win chances by +/- shift/2 on the logit scale, draw share kept, renormalised."""
    if not shift or pd.isna(pH) or pd.isna(pA):
        return pH, pD, pA
    lg = lambda p: math.log(max(p, 1e-6) / max(1 - p, 1e-6))
    ilg = lambda x: 1 / (1 + math.exp(-x))
    h, a = ilg(lg(pH) + shift / 2), ilg(lg(pA) - shift / 2)
    d = pD
    tot = h + d + a
    return h / tot, d / tot, a / tot


def goal_multiplier(eff, sl):
    g = eff.get("goals", {})
    if not g:
        return 1.0
    x = g.get("km20", {}).get("applied", 0) * ((sl["km20"] or 0) / 100) + g.get("short", {}).get("applied", 0) * (1 if sl["rest"] <= 3 else 0)
    return float(np.exp(np.clip(x, math.log(1 - CAP_GOALS), math.log(1 + CAP_GOALS))))


def describe(eff):
    """Plain-English summary for the dashboard."""
    r, g = eff.get("result", {}), eff.get("goals", {})
    if not r:
        return "Not enough games yet to fit the load effects."
    parts = []
    for k, lab in (("gap10", "each extra game the away side has played in the last 10 days relative to the home side"),
                   ("restgap", "each extra day's rest the away side has had relative to the home side"),
                   ("kmgap", "each extra 100 km the away side has travelled in the last 20 days relative to the home side")):
        c = r[k]
        parts.append(f"{lab}: {c['coef']:+.3f} on the home-win logit (p = {c['p']:.2f}{', applied at half weight' if c['applied'] else ', not applied'})")
    gp = []
    if g:
        gp.append(f"own travel: {g['km20']['coef'] * 100:+.1f}% goals per 100 km in 20 days (p = {g['km20']['p']:.2f}{', applied at half weight' if g['km20']['applied'] else ', not applied'})")
        gp.append(f"3 days' rest or fewer: {(math.exp(g['short']['coef']) - 1) * 100:+.1f}% goals (p = {g['short']['p']:.2f}{', applied at half weight' if g['short']['applied'] else ', not applied'})")
    return (f"Result backtest on {r['n']} games against the market price — " + "; ".join(parts) + ". "
            + (f"Goals backtest on {g['n']} team-games — " + "; ".join(gp) + ". " if g else "")
            + f"Applied effects are capped at ±{CAP_LOGIT} on the logit and ±{int(CAP_GOALS * 100)}% on a side's expected goals.")


def save(eff, history):
    OUT.mkdir(exist_ok=True)
    (OUT / "load_effects.json").write_text(json.dumps(eff, indent=1))
    history.to_csv(OUT / "load_history.csv", index=False)
