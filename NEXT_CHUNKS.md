# Next chunks — scoped 19 Dec 2026, not started

Three independent additions Paul asked for. Each is a separate session: clone, read WEEKLY.md and this file, build on a
branch, QA against `out/fixture_blocks.html` locally (`python build.py`), then merge and republish via the normal refresh.
Order is Paul's call; (A) is the smallest, (C) the largest.

## (A) Grid read — rank each game week's fixtures from the results grid — BUILT 20 Dec 2026 (`gridread.py`)
Shipped: This-week columns + sort (Tilt / Grid edge / Grid v odds / Kick-off), per-division ranked game-week tables, Grid read box with the
common-opponent breakdown on the Match preview, `Grid read` sheet in the workbook, `out/grid_read.csv` + `out/grid_backtest.csv`.
Backtest (847 games, as-of): grid lean right 40-45% v the market favourite 42-49% on the same games — a form read, not an edge; shown on the page.
Original scope for reference:
- **Score per fixture** from `data/fixtures_<div>.csv` only:
  - *Common-opponent comparison*: for every opponent both sides have played, compare points and goal difference, matching
    venue where possible (home result v home result, away v away; fall back to any venue at half weight). Average per
    common opponent, report the count (n). Grey out / exclude n < 4.
  - *Venue form*: home side's home record vs away side's away record (pts/game, GD/game), season to date.
  - Combine into `grid_edge` (positive = home) and `grid_lean` (Home/Away/Neutral), and the sample `grid_n`.
- **Two ranking columns** (Paul: "both"): `grid_edge` (clearest matchup, strongest favourite first) and `grid_vs_odds`
  (gap between the grid-implied home/away lean and the match odds in `matchodds_upcoming` / `now_pH`), each sortable.
- **Where it shows**: new columns on the This-week view and `out/this_week.csv`; a per-division "ranked game week" table
  (round n, all fixtures, best to worst) in the dashboard and as a sheet in the workbook; agreement flag where grid lean
  and model tilt point the same way.
- Files: `model.py` (score), `build_dashboard.py` + `dashboard_template.html` (view), `build_xlsx.py` (sheet).

## (B) Game-state layer — TIER 1 BUILT 20 Dec 2026 (`gamestate.py`)
Shipped: Game state tab (sortable table, All/Home/Away scope, four cards), Game state section on the Match preview (both teams, all + venue),
`Game state` workbook sheet, `out/game_state.csv`. Points per team reconcile exactly with the league table. Tier 2 (state-adjusted xG) still open.
Goal minutes are now complete for every played game (`data/goals_<div>.csv`, `goal_matches_<div>.csv`), so tier 1 needs no new source.
- **Tier 1 — from goal times**: per team, minutes spent leading/level/trailing; points won from losing positions and
  dropped from winning positions; goals for/against after 75'; comeback and lead-protection rates. Show on the Match
  preview (both teams side by side) and as a team table. Use as a luck/robustness cross-check, not yet in the rating.
- **Tier 2 — state-adjusted xG (approximation)**: proper game-state xG needs shot-level xG with minutes, which no free
  source gives for the EFL. Approximate with half-splits: football-data `sources/matchodds_*.csv` now has match HxG/AxG,
  and StatsHub `getMatchDetails(include=["teamStats"])` gives xG per half. Weight second-half xG while chasing by 2+ at a
  discount (start 0.6, calibrate), level/one-goal states at full weight. Feed into the re-rating as an alternative xG
  column — keep OddAlerts xG untouched, show both. ~50 StatsHub lookups a week on top of goal minutes; fits the 200/day
  cap but fetch newest first.
- Expectation: modest gain in rating accuracy; biggest payoff in match previews and in explaining luck scores.

## (C) Availability-weighted strength (injuries/suspensions × player contribution)
**Groundwork done 20 Dec 2026** (`availability.py`): data model, loaders, contribution shares, availability index and a damped
strength adjuster (not wired into the model). Header-only templates exist at `data/players_<div>.csv` and `data/team_news_<div>.csv`
(columns documented at the top of the module). `python availability.py` validates whatever is filled and prints the index.
Fetch session recipe: (1) field audit - call `getPlayerStats` on ~6 players of different positions and note which of the template
columns StatsHub actually returns; (2) per club, `getTeam`/`getLineups` for the squad list then `getPlayerStats` per player with
minutes > 0 (~25 lookups a club, 92 clubs - spread over 2-3 weeks under the 200/day cap, newest/biggest clubs first), append rows with
`as_of`; (3) each refresh, `getTeamNews` for every fixture in the next 8 days (~90 lookups) -> `team_news_<div>.csv` keyed by
`match_id` (use `out/this_week.csv` for the ids); (4) `build.py` picks the files up automatically once `model.build_all` calls
`availability.availability(div, fx)` - add that call + the preview/This-week display when the first division is populated.
Replaces the manager-H2H idea (small samples, no evidence of edge). Rationale: EFL prices react slowly to team news and
the pre-season outright line knew none of it.
1. **StatsHub field audit first** (half a session): what `getPlayerStats` / `getLineups` / `getTeamNews` actually return
   per player — confirmed: minutes, rating, goals, assists, xG, shots, tackles, saves, cards; unconfirmed: blocks,
   interceptions, possession won, aerials, xA. Scope the position metrics to what exists.
2. **Player contribution table** per club (`data/players_<div>.csv`): share of team minutes and, by position, of xG+xA /
   G+A (attack), tackles + possession won (midfield), tackles/blocks/interceptions/aerials (defence), saves (GK).
   Backfill ~1,500 players over 2–3 weeks under the 200/day cap; refresh a club's table monthly or when lineups change.
3. **Availability index** per upcoming fixture from `getTeamNews` (+ confirmed lineups when published): % of season
   minutes, attack share and defence share missing, named absentees. Show on the Match preview and This-week.
4. **Rating adjustment** last: scale attack/defence rating components by the missing shares with damping (start 0.5),
   backtest on the season so far before it touches `now_pH/pA`. Earns its keep against the pre-season line and in the
   tilt, not as a correction to the bookmaker's match price (which already knows the team news).

## Housekeeping noted the same night
- `.github/workflows/fetch-sources.yml` works for football-data (all columns incl. HxG/AxG, Pinnacle, Betfair, closing);
  fixturedownload CSV exports return HTML from GitHub runners — try `https://fixturedownload.com/feed/json/<comp>-2026`
  in the workflow next time it is edited (needs a token with `workflow` scope or an edit on github.com).
- football-data HxG/AxG could fill the OddAlerts gap (≈24 Oct–20 Nov) as a separate xG source/column.
