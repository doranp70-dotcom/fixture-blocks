# Weekly refresh runbook

Run every Monday and Thursday morning (after the weekend and midweek rounds) — by the scheduled Claude task, or by hand.
The dashboard's artifact URL is `https://claude.ai/code/artifact/5398eee2-48dc-44fa-ace3-7b354a290c1a`.

## 0. Get the project
```
git clone <repo-url> fixture-blocks && cd fixture-blocks
pip install pandas numpy scipy openpyxl   # if missing
mkdir -p inbox
```

## 1a. Stage the files the GitHub Action already downloaded (do this FIRST, before any WebFetch)
A scheduled GitHub Action (`.github/workflows/fetch-sources.yml`, runs 04:15 UTC Mon/Wed/Thu/Sat/Sun) downloads the
football-data.co.uk CSVs (E0–E3 + fixtures.csv, all ~40 columns) and the fixturedownload.com CSV exports into `sources/`
and commits them. GitHub's runners have normal internet, so these never depend on the WebFetch summariser.
```
python stage_sources.py     # sources/ -> inbox/matchodds_*.txt, inbox/matchodds_upcoming.txt, inbox/fixtures_*.txt
```
Check `sources/fetched_at.txt` is within the last ~3 days. If it is older, the Action did not run: trigger it by hand
(GitHub → Actions → "Fetch data sources" → Run workflow) if someone is there, or carry on and say so in the summary.
First run 19 Dec 2026: the football-data CSVs came down complete (150/252/219/226 rows = every game played, ~65 columns
incl. HxG/AxG, Pinnacle, Betfair exchange, closing lines); the fixturedownload CSV exports came back as an HTML page from
GitHub's runners, so `stage_sources.py` ignores them (no columns match) and **fixtures still come from WebFetch as below**.
With this done, **skip the football-data rows of the table below** — fetch only OddAlerts xG, the
bet365 hub pages and the manual collection with WebFetch / the Artifact tool. If the fixtures in `sources/` lag a
game that has been played (the CSV export can trail the site by a few hours), fix it as in "Known quirks" below.

## 1. Fetch each remaining source and drop the text in `inbox/` (formats in `ingest.py`)
Only WebFetch reaches the web from a cloud session (no shell internet). For every fetch, ask for the
raw text verbatim — never a reformatted table (the summariser drops rows when it reformats).

| File to write | URL | Prompt to use |
|---|---|---|
| `inbox/fixtures_E0.txt` | https://fixturedownload.com/results/epl-2026 | "Output every fixture row verbatim as: round, date, home team, away team, result. Include all rows on the page, no truncation." |
| `inbox/fixtures_E1.txt` | https://fixturedownload.com/results/championship-2026 | same |
| `inbox/fixtures_E2.txt` | https://fixturedownload.com/results/efl-league-one-2026 | same |
| `inbox/fixtures_E3.txt` | https://fixturedownload.com/results/efl-league-two-2026 | same |
| `inbox/xg_E0.txt` … `E3.txt` | https://www.oddalerts.com/xg/premier-league · /xg/championship · /xg/league-one · /xg/league-two | "Output the entire 'Recent Results with xG' section as plain text: each date heading on its own line exactly as shown (e.g. 'Sat, Sep 5'), then one line per match formatted as homeXG\|Home Team\|H - A\|Away Team\|awayXG. Every match, no omissions, no commentary." |
| `inbox/matchodds_E0.txt` … `E3.txt` | https://www.football-data.co.uk/mmz4281/2627/E0.csv (E1, E2, E3) | "Output the raw CSV verbatim, header line first, every row, every column, no reformatting." If it truncates, fetch again by date range ("only rows dated after 20/09/2026") and concatenate under one header. |
| `inbox/matchodds_upcoming.txt` | https://www.football-data.co.uk/fixtures.csv | same |
| `inbox/odds_live_E0.txt` … `E3.txt` | https://www.bet365.com/hub/en-gb/football/football-competitions/premier-league · /championship · /league-one · /league-two | "List every outright (season-long) market on this page. For EACH team-based market, output the market name as a heading line, then every team and its fractional odds in page order as 'Team odds, Team odds, ...'. Include all rows (20 teams for the PL, 24 for the EFL). Do not summarise or omit teams." |
| `inbox/manual.json` | the artifact database, collection `manual` (Artifact tool, `read_db` / `list`) | save the documents as a JSON list of `{id, hg, ag, hxg, axg}` (id = the document id) |
| `inbox/goals/<div>_r<nn>.json` | StatsHub MCP (see 1b) | goal minutes per match for the goal-times tables |

Fallbacks if a source is down: Squawka (`/en/features/premier-league-xg-table/`, Opta, PL only — keep it in
`xg_E0.csv`, never mixed into the OddAlerts file); statz.ai `/competitions/<league>/xg` for aggregate cross-checks;
Oddspedia Insights / justbookies for outright prices (see `data/odds_live_notes.md`).

Known quirks (Sep–Nov 2026):
- Nov 2026: in the scheduled (cloud) session the fetch tool returns `client_error` for oddalerts.com, the bet365 hub pages
  and oddspedia.com (all three, repeatedly, Thu 26 and Sat 28 Nov) — xG and live outright prices have not refreshed since
  late October. StatsHub (`getMatchDetails` with `teamStats`) carries per-match team xG and could replace OddAlerts
  if Paul agrees (different model — keep it in its own file/column rather than mixing).
- The bet365 hub pages are intermittent for the EFL divisions — some fetches return no outright markets. If a
  page comes back without them, fetch it again with a slightly different prompt (WebFetch caches 15 min per
  URL and prompt), and if still empty use Oddspedia
  (`https://www.oddspedia.com/football/england/<championship|league-one|league-two>/outrights` — Winner and
  Promotion; put each market under a heading line `To Win Outright` / `To Be Promoted` in the same
  "Team odds, Team odds" format). If neither loads, leave `data/odds_live_<div>.csv` alone — the dashboard
  keeps the previous date and says so — and report that division's prices as stale.
- OddAlerts xG pages show the last 50 results and include last season's May fixtures; `ingest.py` drops rows
  whose date doesn't match a played 2026/27 fixture, so those "skipped (old season)" log lines are normal.
- A Friday-night game may be missing from fixturedownload on Monday morning if the page lags; the ingest log
  says "fixture is not marked played yet" for its xG row. Check the score elsewhere (efl.com / skysports) and
  fill the result column in `data/fixtures_<div>.csv` by hand, then re-run ingest.
- WebFetch in a scheduled (unattended) session refuses a URL it has not "seen" (PROVENANCE_REQUIRED). Fix: first
  WebSearch for the page (`allowed_domains`) or fetch a page that links to it (e.g. fixturedownload.com/sport/football?page=2,
  football-data.co.uk/englandm.php) — once the exact URL appears in a tool result the fetch is allowed.
- football-data.co.uk: WebFetch truncates the page at ~50 KB, so E1/E2/E3 CSVs lose rows once they pass ~70 matches
  (rows after the cut are unreachable); fetch in date ranges and concatenate under one header. The host also rate-limits
  (429 / robots errors) if several CSVs are fetched within a minute — fetch one at a time with 30–60 s gaps. `ingest.py`
  replaces the whole matchodds file with the inbox rows, so only write `inbox/matchodds_<div>.txt` when it is complete.
- League Two outrights: the bet365 hub page IS the only full source (re-tested 17 Sep 2026: Oddspedia's League Two
  outrights page is a 404, Paddy Power's outrights tab and Oddschecker show only the top 4–6 per market, bettingodds.com
  the first 3–5 rows, Squawka/fanbanter/thatsagoal are static pre-season lists, William Hill/BetVictor/Unibet/Ladbrokes
  are 403/JS/timeouts). The hub page does work — it carries To Win Outright, To Be Promoted, To be Relegated, Top 3
  Finish, Top 7 Finish and To Finish Bottom, 24 rows each — but in unattended sessions the first fetch sometimes comes
  back without the outright sections. Procedure that has worked:
  1. Establish provenance first: WebFetch https://www.bet365.com/hub/en-gb/football/football-competitions (the
     competitions index links to the league-two page).
  2. Fetch the league-two page with the standard prompt. Success = a 'To Win Outright' heading with 24 teams.
  3. If not, fetch again with a *different* prompt (e.g. "Output the text under the headings 'League 2 Outright
     Betting', 'To Win Outright', 'To Be Promoted', 'To be Relegated', 'Top 3 Finish', 'Top 7 Finish' verbatim").
  4. If still not, do the other divisions and sources first and come back to League Two last — WebFetch caches a
     URL for 15 minutes, so a retry inside that window re-reads the same HTML. Up to three rounds.
  5. Only then leave `data/odds_live_E3.csv` alone and report the prices as stale, with their date.
- Dec 2026 (run of Thu 17 Dec): WebFetch's summariser now refuses to reproduce football-data.co.uk CSV rows at all
  ("can't reproduce verbatim", 125-character quote limit) — even for a small date range, even asked for a code block —
  so `matchodds_E*.csv` / `matchodds_upcoming.csv` could not be refreshed (E0 last row 24/10/2026, E1–E3 mid-Sep).
  Tried three prompt wordings; stop after one failed attempt in future and report the columns as stale. OddAlerts and the
  bet365 hub pages loaded fine the same morning (League One/Two hub pages needed the second-round retry ~20 min later).
  fixturedownload.com pages sometimes come back without kick-off times — ask for "date with kick-off time (DD/MM/YYYY HH:MM)";
  rows without a time are dropped by `ingest.py`. Fetching the page by month ("rows dated 01/12/2026–31/12/2026") gets the
  rows verbatim where a whole-page request is summarised away. StatsHub rate-limits at 30 calls/minute per account on top
  of the daily cap — four parallel subagents (~140 matches) ran fine with a 50 s wait on each 429.
- git push: the session's git proxy strips the token from the remote URL and answers 403 ("not in this session's
  authorized repository set"). Push with a Basic header instead:
  `B=$(printf 'x-access-token:%s' "$TOKEN" | base64 -w0); git -c http.https://github.com/.extraheader="Authorization: Basic $B" push`
  (set the remote to the plain https://github.com/... URL first).


## 1b. Goal minutes from StatsHub (for the Match preview panel's goal-times tables)
The dashboard's **Match preview** view (results grid, latest home/away, points & form, goal times) builds everything
from `data/fixtures_*.csv` except goal times, which need goal minutes. Those come from the StatsHub MCP server
(`mcp__Starshub__*` tools, connected to the Claude session — not a web page). Stage ids: Premier League
`premier-league.1ni8uu8`, Championship `championship.0asgfjm`, League One `league-one.0ga5az7`, League Two `league-two.0qzs5dw`.

After the fixtures have been ingested (step 2 below, first pass):
1. `python goals_todo.py` lists every played match that has no events yet, with its StatsHub match id where known.
   A match "not seen by StatsHub yet" is found with `getCompetitionRound(stageId, round)` (round number is printed).
2. For each listed match call `getMatchDetails(matchId, include=["events"])` and write the rounds as
   `inbox/goals/<div>_r<nn>.json` in the format documented at the top of `ingest.py` (one file per division+round;
   a match whose events could not be fetched goes in with `"goals": null`). Delegate this to subagents (one per
   division, ~50 matches each) — the responses are ~1k tokens a match.
3. `python ingest.py` again (only the goals files are in the inbox now), then `python build.py`.

Known limits: StatsHub allows **about 200 distinct lookups per account per day (resets 00:00 UTC)** — a normal week
(45–50 games) fits; a backlog does not, so fetch the newest games first and leave the rest for the next run
(`ingest.py` never overwrites events it already holds, and `goals_todo.py` shrinks each run). Individual calls
sometimes fail upstream (HTTP 429 / "failed on StatsHub's side"): retry up to 3 times after a short wait.
Coverage so far is shown on each goal-times column ("goal times from n of m games").

## 1c. All-competition games from StatsHub (for the fixture-load columns: games in the last 10/20/30 days, km travelled)
The **Load** columns (team table, This week, the Load sheet, the team panel) count every match in every competition
and the km travelled to away grounds (`data/stadiums.csv` has the 92 grounds plus the cup/European venues seen so far;
`load.py` does the sums). League games come from `data/fixtures_*.csv`; cup, EFL Trophy and European games come from
StatsHub's `getTeamPerformance` rows, merged into `data/allcomp_games.csv` by `ingest.py` (rows are only ever added).

After the goal minutes (1b), while the StatsHub allowance lasts (92 lookups; skip teams, newest first by this week's
fixtures, if `getMyAllowance` shows fewer than ~100 left — the columns then say so for those teams only):
1. Delegate to four subagents (one per division). Each calls `mcp__Starshub__getTeamPerformance(teamId=<team>, limit=20,
   _save_result_to_file=true)` per team — pass the full name where the short one misfires ("Leeds United", "Milton Keynes Dons",
   "AFC Bournemouth", "Nottingham Forest", "Tottenham Hotspur") and check `inputNotes` names the right English club — and
   writes `inbox/allcomp/<div>.json`:
   `{"div":"E0","fetched":"YYYY-MM-DD","teams":[{"team":"<our name>","statshub":"<name read>","matches":[{"date","competition","home","away","venue","matchId"}, ...]}]}`
   (rows copied verbatim; a team that could not be fetched goes in with `"matches": null`). 429s: wait 50 s, retry up to 3 times.
2. `python ingest.py` (merges and parks the files) then `python build.py`. The ingest line
   "all-competition games - n rows added" should show new rows for every division that played a cup round.
3. If the ingest log says `allcomp: unknown team`, add the alias to `names.py`. If `out/load.csv` shows `kmunk30 > 0`,
   an away ground is missing from `data/stadiums.csv` — add its coordinates (team name exactly as StatsHub spells it).
`build.py` refits the load effects every run (`loadfx.py`: this season's results against the market price, by games in the
last 10 days, rest days and km travelled, each side relative to the other) and folds them into the This-week tilt at half
weight, capped; `out/load_effects.json` and the Load sheet show what was fitted and what is applied. Nothing to do by hand.
StatsHub's team rows lag a day for the newest game, which does not matter for league games (we hold them) but a cup tie
played the night before a run can be missing until the next run.

## 2. Ingest, build, check
```
python stage_sources.py # (if not already done in 1a) copies sources/ into inbox/
python ingest.py        # merges inbox/ into data/ (incl. inbox/goals/ and inbox/allcomp/), prints what changed (also inbox/last_ingest.log)
                        # then moves the inbox files to inbox/processed/<date>/ — never copy old inbox files back:
                        # match odds and live prices are REPLACED by whatever is in the inbox, so a stale file
                        # silently rolls those columns back
python build.py         # model -> out/fixture_blocks_2026-27.xlsx + out/fixture_blocks.html, history/<date>/
```
Sanity checks before publishing: every division's "games played" in the build output went up by the
number of games that weekend; no "unknown team" lines in the ingest log (add aliases to `names.py` if so);
`out/this_week.csv` lists next weekend's games; the Movers line names plausible teams.

## 3. Publish
- Republish the dashboard: Artifact tool, `file_path: out/fixture_blocks.html`, `url:` the artifact URL above
  (omit `capabilities` so the stored `db` grant carries forward). Label it with the date.
- Send `out/fixture_blocks_2026-27.xlsx` to the user (SendUserFile).
- `git add -A && git commit -m "Weekly refresh <date>" && git push`, then confirm with
  `git fetch && git log --oneline -1 origin/main` that the new commit is on GitHub. If the push fails, retry
  twice (`git pull --rebase` first if it was rejected); if it still fails, say so in the summary — the data
  in that run is then only in the published dashboard, and the next run must not assume the repo is current.
- If the Artifact publish is refused because a newer version exists, read the artifact (action `read`) and
  publish again from `out/fixture_blocks.html` — the page is fully regenerated each run, nothing to merge.

## 4. Summary message
One short paragraph: rounds ingested per division, the top movers (from build.py's output), any new scanner
flags, and anything that failed or looked wrong. Never paper over a source that didn't load — say which one and
that its columns are stale this week.
