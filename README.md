# Basketball Intelligence Platform

**Live dashboard:** https://basketball-intelligence-platform.streamlit.app

A local-first NBA data platform: ingest NBA stats and team salaries, warehouse
them in DuckDB, model them with dbt, and serve a public dashboard covering
players and teams (with advanced stats on both), games, the schedule, team
finances and game predictions across 47 seasons of NBA history. Natural-language
Q&A is not built yet; see Status / roadmap below.

## Screenshots

**Overview** - best record, league and efficiency leaders, conference standings
![Overview](site_pictures/overview.png)

**Players** - the All players tab: a filterable league table with Basic,
Shooting and Advanced column sets; a click on a row opens that player
![Players](site_pictures/players.png)

**Player** - one player's season in a section per question: game by game,
shooting and advanced stats against the league, and a colour-coded game log
![Player](site_pictures/player.png)

**Teams** - the Team tab: one team's ratings and record splits, where it
ranks in the league on 15 stats, then a breakdown of its players in each area
![Teams](site_pictures/teams.png)

**Team stats** - every team's ratings and Four Factors in one table
![Team stats](site_pictures/team-stats.png)

**Games** - today's games, or any day's from a calendar, or one team's season;
click a finished game for its box score, score-margin flow chart and shot chart
![Games](site_pictures/games.png)

**Finances** - every team's payroll against the cap, tax and apron lines,
with a plain-English summary and the team's biggest contracts
![Finances](site_pictures/finances.png)

**Predictions** - the next week of games as a compact list with the model's
pick, chance and margin, plus its track record
![Predictions](site_pictures/predictions.png)

**Arcade** - Starting Five (five quick picks, then see how many games they
win, with 60 the goal), Higher or Lower and Mystery Player, with the full team builder behind a switch
![Arcade](site_pictures/arcade.png)

## Architecture

```
stats.nba.com (via nba_api)        Basketball-Reference (team salary pages)
        |  rate-limited ingestion          |  throttled scrape
        v                                  v
data/raw/*.parquet                 raw extracts, one file per season, each
                                   written whole or not at all
        |  scripts/load_to_duckdb.py
        v
warehouse/next/basketball.duckdb   a copy of the DuckDB warehouse (raw schema)
                                   that the refresh builds into
        |
        v
dbt (dbt-duckdb)
        - seeds         salary cap / tax / apron history, team codes
                        (both hand-curated)
        - staging       clean, rename, type raw tables (views)
        - intermediate  pair each team-game with its opponent
        - marts         every number the site shows: player seasons, stints,
                        careers and game logs, team seasons, standings,
                        league ranks and percentiles, defensive on/off,
                        game features, team finances, contracts, graded
                        predictions
        |
        v
ml/                                game prediction model; appends predictions to
                                   data/predictions/history.csv (committed);
                                   scores every player-season for the Arcade
        |  every required step passed: the copy is swapped onto
        |  warehouse/basketball.duckdb
        v
GitHub Release (data-v1)           the published warehouse file, then version.txt
        |  downloaded on boot, re-checked hourly
        v
dashboard/ (Streamlit + Plotly)    the public app; reads the marts through
                                   dashboard/lib/data/
```

Every Python stage imports `core/`, a small shared package: where the data
lives, crash-safe file writes, the constants and team-code facts the
pipeline and the pages share, and search-text folding. Each rule is defined
once, there or in a dbt mart.

`scripts/weekly_refresh.py` runs that whole chain every morning from a local
Windows Scheduled Task (see "How the data refresh works" below). A diagram of the full system, including CI and
hosting, is in [docs/architecture.excalidraw](docs/architecture.excalidraw)
(open it at excalidraw.com), and the reasoning behind the main choices is in
[docs/adr/](docs/adr/).

## Data sources

Game data comes from the **unofficial stats.nba.com API** via the
[`nba_api`](https://github.com/swar/nba_api) Python package:

| Dataset | Endpoint | Grain | API calls |
|---|---|---|---|
| Player box scores | `LeagueGameLog` (player mode) | player × game | 1 per season |
| Team box scores | `LeagueGameLog` (team mode) | team × game | 1 per season |
| Play-by-play | `PlayByPlayV3` | event | **1 per game** |
| Player advanced stats | `LeagueDashPlayerStats` (Advanced) | player × season | 1 per season |
| Player base stats, for fouls drawn (PFD) | `LeagueDashPlayerStats` (Base) | player × season | 1 per season, 2005-06 on |
| Team advanced stats | `LeagueDashTeamStats` (Advanced) | team × season | 1 per season |
| Team play types (offense and defense) | `SynergyPlayTypes` (team, 9 play types x 2 sides) | team x season x play type | 18 per season, 2024-25 on |
| Team shot zones (taken and allowed) | `LeagueDashTeamShotLocations` (Base and Opponent) | team x season | 2 per season, 2024-25 on |
| Schedule | `ScheduleLeagueV2` | game, including unplayed | 1 per season |
| Player index | `CommonAllPlayers` | player (all-time) | 1 |
| Teams | `nba_api` static data | franchise | 0 |

Net rating and PIE are the NBA's own official advanced stats, available from
1996-97 onward. Earlier seasons derive the equivalent rate stats from box
scores instead (see `stg_player_advanced.sql` and `mart_player_season.sql`
for the exact cutoffs).

Because the API is unofficial and throttles aggressive clients, every request
goes through a rate limiter (≥1.5s between calls) with exponential-backoff
retries. Play-by-play is the expensive dataset (~1,300 calls for a full
season), so each run adds only games the season's file doesn't hold yet, newest
first, at most 120 by default (the same cap the weekly refresh uses). Change it
with `--pbp-games N` or pull everything missing with `--all-pbp`.

Salary data is not available from nba_api, so it is scraped separately from
**Basketball-Reference** (`ingestion/team_payroll_ingest.py`, one request per
3.5 seconds), back to 1984-85:

| Dataset | Grain | Rows |
|---|---|---|
| Team payroll | team × season | 1,200 |
| Player salaries | salary line (player × team × season) | ~19,300 |

League salary cap, luxury tax and apron levels are a hand-curated dbt seed
(`seeds/salary_cap_history.csv`), since they are league announcements rather
than something derivable from a source table.

Payroll here is the sum of the salaries Basketball-Reference lists for a
team's season, which approximates the league's official tax bill rather than
reproducing it: the real bill prorates mid-season trades and counts money
owed to waived players. Checked against the one season with a clean official
comparison, 2023-24: all eight teams that actually paid tax are over the line
here, and so are four more that finished within $2.5M of it
(`dbt/basketball_intelligence/tests/assert_team_finances_flags_2023_24_taxpayers.sql`).

Photos of players the NBA has no headshot for come from Wikimedia Commons, each
with its author and licence in `dashboard/assets/player_photos.csv` and on the
cards that show it (`scripts/build_player_photos.py`).

## Project layout

```
core/                              # shared by every stage: paths, atomic writes and
                                   # retries, constants, team codes, seasons, text, formats
ingestion/nba_ingest.py            # NBA game data into data/raw/*.parquet
ingestion/team_payroll_ingest.py   # Basketball-Reference salaries into data/raw/
scripts/load_to_duckdb.py          # data/raw into the warehouse (raw schema)
scripts/weekly_refresh.py          # the whole pipeline in a copy, then swap and publish
scripts/backfill_team_payroll.py   # one-time salary history backfill
scripts/health_check.py            # is the data fresh and the API still reachable
dbt/basketball_intelligence/       # dbt project (seeds / staging / intermediate / marts)
ml/                                # game predictions (lineup_model.py), backtest, scoring,
                                   # player impact model (player_impact.py)
dashboard/app.py                   # Streamlit app entry point
dashboard/lib/data/                # read-only queries, one module per domain
dashboard/lib/                     # charts, cards, theme, simulator, franchise lineage,
                                   # payroll wording, stat glossary, matchup and
                                   # compare helpers
dashboard/views/                   # one module per page; arcade/, players/ and teams/
                                   # are packages (one module per game or tab)
data/predictions/history.csv       # every published prediction (committed)
data/fixtures/                     # small real-data slices CI builds its warehouse from
tests/                             # pytest suite
docs/adr/                          # architecture decision records
logs/refresh_runs.jsonl            # one line per refresh run (committed)
warehouse/, data/raw/              # generated locally (gitignored); BIP_DATA_HOME
                                   # moves them out of the repo
```

## Dashboard

`streamlit run dashboard/app.py` gives you a dark, FotMob-inspired stats app.
Stats a casual fan may not know carry a small ⓘ that explains them on hover,
all drawn from one glossary (`dashboard/lib/glossary.py`).

- **Overview**: the team with the best record, league leaders, efficiency
  leaders (true shooting, usage, game score, assist-to-turnover), conference
  standings, latest games
- **Players**: a search box for any player (retired ones included) above five
  tabs. *All players* is the filterable league table for a season or the whole
  career, with Basic (age included), Shooting, Advanced and Defense column
  sets (rate stats such as true shooting, usage and game score; like the
  other sets, the table lists players over its min-games slider) and a G / F /
  C position filter; a click on a row opens that player.
  Official NBA figures are used where the league publishes them (1996-97 on)
  and box-score derivations fill in earlier seasons. *Player* has a bio line
  under his name (position, height, weight, age, birthdate, country, college,
  draft) and one section per question: season by season (his every season
  and career in the same column sets), game by game (a trend for any
  stat, 5-game rolling average), shooting against the league, advanced stats
  and defense as percentiles among players over a minutes floor (defense
  uses the NBA's defender tracking from 2013-14 and hustle stats from
  2016-17, plus fouls per 36 from the box score, where fewer rank higher
  though rim protectors foul more as part of the job), and a game log tinted
  green or red against his own season average. *Similar players* ranks the
  players whose season plays most like his (5 to 25 of them). The profile is
  split into weighted blocks: shot diet 1.5 (share of his shots at the rim,
  in the paint, from mid-range, the corner and above the break, from the
  NBA's shot locations, 1996-97 on), play type 1.5 (share of his
  possessions in isolation, pick-and-roll, post-ups, spot-ups, cuts and the
  rest, from Synergy, 2015-16 on), creation 2, rebounding 1.5, defense 1.5
  and role size 1. Each stat is z-scored over the season's players over a
  minutes floor and capped at 3 standard deviations, small play-type samples
  are pulled toward the league average, and players are ranked by weighted
  distance, with a 0-100 match score overall and per block. So players are
  matched on how they score, not how much, and role weighs least so stars
  aren't matched just for being stars; `scripts/evaluate_similarity.py`
  scores the model (a player's season should find his own next season, and
  a list of known pairs should hold) and writes
  [docs/similarity-evaluation.md](docs/similarity-evaluation.md). A switch
  shows the same list four ways: the Overview (box score and every block's
  match score), Scoring style (shot zones, 3PA/36, free-throw rate, fouls
  drawn per 36 and play types), Defense, and Rebounding & creation, each
  with its blocks' match scores and his own line on top; a stat the season
  lacks is left out with a note. A click on a row opens that player. *Compare* opens on the player you have open,
  or the season's top scorers when nobody is. It sets two player-seasons from any era side by
  side: a percentile radar, with each player ranked against his own season's
  qualified players, plus per-game bars; or Scoring, Advanced and Defense
  (defender tracking, hustle stats, on/off) as paired percentile bars. *Scatter* plots any two player stats
  for a season, with a minimum-games and team filter; the Defense section's
  stats (fouls per 36 included) and fouls drawn per 36 (2005-06 on) are
  offered for the seasons their source covers
- **Teams**: four tabs. *Team* has record and seed, net/offensive/defensive
  rating and pace with league ranks, the team's payroll, home/away, last-10,
  streak, close-game and vs-winning-team records and a per-game margin chart.
  Three views for investigating a team: *How they rank in the league*
  (percentile bars for 15 stats, with the value and rank printed on each),
  *Player breakdown* (pick an area, such as scoring efficiency, ball
  security, rebounding or fouling, and see the rotation's numbers against
  the league median; "defense on/off" is the NBA's lineup number from
  2007-08 and an estimate before, see
  [ADR 0006](docs/adr/0006-known-limitations.md)) and *Compare two stats*
  (any two team stats across all 30 teams). The roster follows.
  *Scouting* (2024-25 on) shows how a team plays (play-type mix and shot
  diet against the league, and who runs each play type most), its strengths,
  and a Weaknesses table: each place it ranks in the league's bottom third on
  defense or ball security, and which teams are likely able to punish it
  (pick one to see the teams and their players), labelled Real threat, Star-dependent, Latent or Team-level threat from a
  team check (they do it often and well) and a personnel check (capable
  players in their current rotation). It is the one place on the site with
  labels and likelihood sentences, shown beside the numbers behind them.
  Flags are likelihoods from season numbers; the tab doesn't know who is
  injured. Upcoming games (next 14 days) are flagged on observed play-type
  numbers only: the opponent runs a play 12+ times a game at or above league
  points per possession and the team allows 0.05+ above league on it, with
  those numbers printed. *Team stats*
  is every team's table with Basic, Advanced (ratings, pace) and Four Factors
  column sets; a click on a row opens that team. *Standings* has last-5 form
  for either conference or the whole league. A player traded mid-season counts
  on each roster only for the games he played there, and the Players tables
  label him with both teams (CHI → BOS)
- **Games**: opens on today's games. The arrows step a day, the calendar jumps
  to any day back to 1979-80, and a team shows its whole season. A finished
  game shows its top scorer and opens on its own page, with a link to share:
  final score, box scores and, for games with play-by-play ingested, a
  game-flow (score margin) chart and shot chart. An upcoming game shows its
  tip-off (Eastern) and the model's pick. From 2024-25, a day's upcoming
  games also get Scouting flags:
  a table of the plays that line up in each game on observed numbers (a team
  runs it 12+ times a game at or above league points per possession, and the
  other team allows 0.05+ above league on it)
- **Finances**: every team's payroll for a season against that year's salary
  cap, luxury tax and (2023-24 on) apron lines, with an explainer of what the
  lines mean. Each team gets a plain-English summary, its biggest contracts,
  and its payroll history. Relocated teams are one franchise, following the
  contracts: Seattle's 1984-2008 payroll sits with Oklahoma City, and the
  original Charlotte Hornets' with New Orleans. Seasons where the source's
  salary data is incomplete show as gaps rather than misleadingly low totals,
  and the page says when the salary data was last updated
  *Contracts* lists every deal on a team's books today, up to six seasons ahead, with
  player and team options marked, and *Glossary* explains the cap, contracts and draft picks
- **Predictions**: the next 7 days as a compact list grouped by date: tip-off
  (Eastern), the matchup with the favourite in its team colour, its chance
  and the margin ("by 6"), with games under 55% marked a toss-up. Once games
  settle: accuracy, Brier score and margin error, a calibration chart (how
  often a 70% favorite actually won) in a collapsed section, and the 10 most
  recent results with ✓/✗, all read from the `mart_settled_predictions`
  mart. Later games are on the Games page. The model (`lineup-v3`,
  `ml/lineup_model.py`) rates every team in points, estimates from recent box
  scores who is likely to play and for how long, adds up what those players
  have been worth, and weighs both with home court and rest. It does not read
  injury reports, so a player ruled out today still counts until he misses a
  game. On 4,171 games it had not been tuned on (2023-24 to 2026-12-28) it
  picked 67.6% of winners with a Brier score of 0.206, against 66.0% and 0.213
  for the version before it on the same games. That test used results
  through the day before each game; the live record grades first picks, made
  up to 7 days ahead, which have less to go on
  ([ADR 0012](docs/adr/0012-lineup-based-prediction-model.md); compare them
  with `python -m ml.backtest`). Each game is graded on its first prediction,
  and the track record shows each model version's numbers apart (`ridge-v2`,
  December 2026, used Elo, form and back-to-backs; `ridge-v1`, before it, Elo
  alone)
- **Arcade**: games on top of the full history. *Starting Five* offers
  three players for each spot, then says how many games the finished team would
  typically win, from what each player was worth on the court, and which real
  teams were most like it.
  *Higher or Lower* (which
  player-season averaged more, streak scoring), *Mystery Player* (identify a
  notable season from progressively revealed clues) and *Build a
  whole team*: pick an 8-man rotation from one season or all-time under a credit budget
  and choose who starts, or draft one spot at a time by picking one of three
  offered players (a hidden 34-40 credit budget decides who is offered), then
  see a projected record (1,000 simulated seasons, stable for the same
  roster) and play out single seasons game by game. Players are rated by
  `ml/player_impact.py`, a ridge model fit on individual on-court plus-minus
  using box-score rates relative to each season's league average, so players
  from different eras compare fairly
- **Dev Lab** (owner-only): SQL workbench with schema browser, read-only
  queries, CSV/JSON/Parquet export, and a quick chart builder.
  Unlocked by `DEV_PASSWORD` in `.env` (copy `.env.example`); hide it
  entirely on public deploys with `DEV_LAB_ENABLED=false`.

To put the app on the public internet for free, see [DEPLOYMENT.md](DEPLOYMENT.md).

## Setup

Requires Python 3.12, the version CI, the Docker image and the Streamlit
Cloud app run. The lock files pin exact package versions for it.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-dev.txt
pre-commit install

# Optional: the Dev Lab password, and BIP_DATA_HOME to keep the data
# outside the repo (see CONTRIBUTING.md)
copy .env.example .env
```

[CONTRIBUTING.md](CONTRIBUTING.md) covers the lock files, the data location
variables, the test and lint commands, and the rules for changing the
warehouse.

## Running the pipeline

```powershell
# 1. Verify API connectivity (one small request, writes nothing)
python ingestion\nba_ingest.py --smoke-test

# 2. Ingest a season (defaults to the current season, up to 120 new games of play-by-play)
python ingestion\nba_ingest.py --season 2025-26 --pbp-games 120

# 2b. Or backfill history (resumable; skips seasons already on disk).
#     1979-80 is the start of the 3-point era; earlier seasons lack most stats.
python ingestion\nba_ingest.py --backfill 1979-80 --pbp-games 0

# 2c. Birthdates are one request per player, so a normal run fetches at most
#     50 new ones. Fetch them all once (about 2 hours for ~3,900 players):
python ingestion\nba_ingest.py --birthdate-backfill --pbp-games 0

# 2d. On/off is one request per team per season (2007-08 on). A dataset new
#     to the code reaches older seasons only through a backfill:
python ingestion\nba_ingest.py --backfill 2007-08 --pbp-games 0

# 2e. Shot locations (1996-97 on, one request per season), play types
#     (2015-16 on, one request per play type per season) and base stats for
#     fouls drawn (2005-06 on, one request per season), for Similar players:
python ingestion\nba_ingest.py --backfill 1996-97 --pbp-games 0

# 3. Load raw parquet into DuckDB
python scripts\load_to_duckdb.py

# 3b. Backfill team salaries, 1984-85 on (about 70 minutes at the source's
#     rate limit; needs step 3 first, since it reads the team list from the
#     warehouse), then load again to pick the new files up
python scripts\backfill_team_payroll.py
python scripts\load_to_duckdb.py

# 4. Build and test the dbt models: seeds first (the salary cap and team
#    code tables are hand-curated, not derived from a raw source), then
#    each model followed by its tests. dbt does not read .env, so if you
#    set BIP_DATA_HOME there, point dbt at the same warehouse first
$env:BIP_WAREHOUSE = python -c "from core import paths; print(paths.warehouse_path())"
cd dbt\basketball_intelligence
dbt build --profiles-dir .
cd ..\..

# 5. Score every player-season for the Arcade team builder, then predict
#    the upcoming games and score any that have finished
python -m ml.player_impact
python -m ml.predict
python -m ml.evaluate

# 6. Run the test suite (CONTRIBUTING.md has the CI-style run)
python -m pytest -q

# 7. Explore locally in the dashboard (same app as the live deploy)
streamlit run dashboard\app.py
```

Staging models land as views in the `main_staging` schema of
`warehouse/basketball.duckdb`, e.g.:

```sql
select player_name, round(avg(points), 1) as ppg
from main_staging.stg_player_game_logs
group by 1 order by ppg desc limit 10;
```

## How the data refresh works

`python scripts\weekly_refresh.py` runs steps 2 to 5 for the current season,
then publishes. A Windows Scheduled Task runs it daily at 6:00 AM (it was weekly until
November 2026; the script and task keep their "weekly" names).

- **It builds in a copy.** The run copies the warehouse to
  `warehouse/next/basketball.duckdb` and every step writes there. Only when
  every required step passes is the copy swapped onto the real file and
  uploaded. A failed run deletes the copy, so the site keeps last week's
  data instead of half of this week's.
- **Three steps are optional.** The salary scrape, the Arcade's player
  ratings and the game predictions can fail without stopping the run. The
  warehouse keeps last week's salary and rating tables, and the picks
  already published stay, with none added for new games.
- **Play-by-play accumulates.** Each run adds up to 120 games the season's
  file doesn't hold yet, so older games keep their game-flow and shot
  charts.
- **Predictions are kept in git.** New predictions are appended to
  `data/predictions/history.csv`, which is committed with the run log. A run
  that doesn't publish puts the file back as it found it. One case is out
  of step until the next run: if the swap succeeds but the upload fails,
  the local warehouse is already the new one (with that run's predictions)
  while the CSV is rolled back. The next run's load rebuilds the
  predictions table from the CSV, so it heals.
- **`--no-publish` is a dry run.** Every step runs against the copy, then
  the copy is deleted: nothing is swapped, uploaded or committed.
- **Every run leaves a record.** `logs/refresh_runs.jsonl` gets one line
  per run (committed), and `logs/runs/<run time>/` holds each step's full
  output.

[DEPLOYMENT.md](DEPLOYMENT.md) covers the scheduled task and publishing, and
[ADR 0009](docs/adr/0009-atomic-writes-and-building-the-warehouse-in-a-copy.md)
explains why it works this way.

## Status / roadmap

- [x] Ingestion with rate limiting; 47 seasons backfilled (1979-80 to 2025-26,
      ~1.09M player-game rows, ~106K team-game rows) plus play-by-play for
      recent games. Game logs land as one parquet per season under
      `data/raw/player_game_logs/` etc., so backfills resume where they left off
- [x] DuckDB warehouse with `raw` schema
- [x] dbt staging (21 models), intermediate (1) and marts (19), plus salary
      cap history and team code seeds; 172 dbt tests and 1,397 pytest cases.
      CI runs ruff, mypy, `dbt build` and pytest against small committed
      fixtures cut from the real data (`data/fixtures/`), which cover every
      era the tests check; the 35 tests that need all seasons are marked
      `full_warehouse` and run locally only
- [x] Advanced metrics: per-possession ratings, usage and rate stats, four
      factors; shown on Players (All players > Advanced, and the Player tab)
      and Teams (Team stats). Official NBA advanced stats pulled for 1996-97
      onward (one API call per season); earlier seasons derived from box
      scores, and withheld entirely before 1985-86 where the source has no
      rebound or turnover data
- [x] Team payroll and per-player salaries vs salary cap, luxury tax and apron
      lines (Basketball-Reference, 1984-85 on; Finances page)
- [x] Game predictions: team ratings and expected lineups, evaluated with a
      walk-forward backtest and one held-out test (`ml/`; Predictions page).
      The public track record starts with the 2026-27 season and grades each game once it is played
- [x] Arcade team builder: a player impact model (ridge on on-court
      plus-minus, era-relative box-score rates) and a numpy season and playoff
      simulator
- [x] Daily scheduled refresh (`scripts/weekly_refresh.py`, local Windows
      Scheduled Task), built in a copy and swapped in only when it passes. It
      re-fetches the current season's game logs in full (one call each) and
      adds only the play-by-play it doesn't hold yet
- [ ] Play-by-play for older games: it accumulates from October 2026 on,
      and earlier games aren't backfilled (`--all-pbp` can, slowly)
- [ ] Alerting when a scheduled refresh fails or stops running
- [x] On/off: the NBA's lineup-based on/off from 2007-08 (one call per team
      per season), an estimate for 1996-97 to 2006-07
- [ ] Lineup data, and on/off before 2007-08 (needs possession-level
      substitution parsing)
- [ ] Full Q&A dashboard (natural-language questions over marts)
