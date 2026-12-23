# Test fixtures

CI can't reach stats.nba.com, so it builds its warehouse from these files:
`.github/workflows/tests.yml` copies everything here into `data/raw/`, runs
`scripts/load_to_duckdb.py` and `dbt build`, then
`pytest -m "not full_warehouse"`. The layout mirrors `data/raw/` (one parquet
per season under each dataset). Every file is cut from the real ingested data.
Whole seasons are copied byte for byte, and the payroll slices keep only the
team-seasons named below. Keep each file under about 2 MB.

| Files | What they let CI test |
|---|---|
| `players.parquet`, `teams.parquet` | the player and team dimensions |
| `player_game_logs/`, `team_game_logs/` `1979-80`, `1984-85` | the incomplete-box-score era: percentages and ratings that must stay null or be withheld |
| `player_game_logs/`, `team_game_logs/` `1990-91` | a complete pre-1996-97 season: the "estimated from box score" ratings in `mart_team_season`, the derived usage in `mart_player_season`, and ages counted back from 1996-97 |
| `player_game_logs/`, `team_game_logs/` `2024-25` | a modern season: official advanced stats, game features, standings |
| `player_advanced/`, `team_advanced/` `1996-97` | the first official advanced season, which gives 1990-91 players their age (the Arcade's ages test) |
| `player_advanced/`, `team_advanced/` `2024-25` | the official advanced stats beside the 2024-25 box scores |
| `team_payroll/`, `team_payroll_players/` `1984-85`, `2024-25` | two whole payroll seasons (all 23 and 30 teams), so `assert_payroll_covers_every_team` sees a full league |
| `team_payroll/`, `team_payroll_players/` `1986-87` (DEN, GOS), `1988-89` (MIA), `1989-90` (BOS), `1998-99` (HOU), `2009-10` (BOS), `2023-24` (the eight taxpayers) | exactly the team-seasons the `assert_team_finances_*` known-case tests name, so each test finds its rows. 1986-87 GOS has no salary rows at all |
| `team_future_contracts/2026-27` | every team's contracts page as read on 2026-12-23: `mart_team_future_contracts` and the Finances page's Contracts tab |
| `bbref_contracts_page.html` | the Spurs' contracts table from Basketball-Reference, for the contracts parser tests |
| `player_bio.parquet` | the whole PlayerIndex answer (every player ever): `mart_player_bio`, the bio line and the position filter |
| `player_birthdates.parquet` | 30 players' CommonPlayerInfo birthdates: 8 from 1990-91 whose careers ended before 1996-97 (their age comes from the birthdate, `assert_player_age_fallback`), 7 more 1990-91 players and 15 from 2024-25, LeBron James among them |
| `player_defend_overall/`, `player_defend_rim/`, `player_hustle/` `2024-25` | defender tracking and hustle stats beside the 2024-25 box scores: the Defense section and column set |
| `player_shot_locations/`, `player_play_types/` `2024-25` | shot zones and Synergy play types beside the 2024-25 box scores: `mart_player_scoring` (a traded player's teams added up, the incomplete stints the NBA's answer leaves, e.g. Luka Dončić's LAL rows) and the Similar players Shot diet and Play type blocks |
| `team_play_types/`, `team_shot_locations/` `2024-25` | team play types and team shot zones, offense and defense, beside the 2024-25 box scores: `mart_team_style`, `mart_player_skill` and the Teams page's Scouting tab |
| `player_base/2024-25` | the NBA's base stats beside the 2024-25 box scores, for fouls drawn: `stg_player_base`, `mart_player_scoring.fouls_drawn_per_36` (`assert_player_fouls_drawn`), the Similar players Scoring style view and the Players scatter |
| `player_on_off/2024-25` | the NBA's on/off for all 30 teams in 2024-25: official on/off, including traded players (Zach LaVine, CHI then SAC) |
| `play_by_play/2025-26.parquet` | shot charts and the play-by-play grain test |
| `schedule/2026-27.parquet` | upcoming games for the predictions |
| `bbref_team_salary_page.html` | one Basketball-Reference team page, for the payroll parser tests |

If you add a known-case dbt test that names a team-season, add that
team-season's payroll rows here too. Otherwise CI can't find the row and the
test fails.
