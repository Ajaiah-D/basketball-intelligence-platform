# 0012. Predict games from expected lineups, not team form alone

**Status:** Accepted

## Context

`ridge-v2`, served from December 2026, knew a team only by its results:
Elo, the season's average margin, the last ten games and back-to-backs.
It could not tell a team at full strength from one whose best player had
been out for a month, and it took weeks to notice a summer trade. Its
spread was fixed at 13.5 points and its home margins ran about 1 point high
(`0006-known-limitations.md`).

The warehouse already holds what it takes to do better: every player's box
score, with plus-minus, since 1996-97.

## Decision

Serve `lineup-v3`. For each game it combines:

- **Team ratings** (`ml/team_ratings.py`). A rating in points per team,
  updated after every date by a Kalman filter: margins count rather than
  wins, part of three-point shooting luck is taken out, and a rating moves
  faster when little is known about the team. Between seasons it keeps 69%
  of its distance from average.
- **Expected lineups** (`ml/lineups.py`). A player is on the roster of the
  team he last played for. Two gradient-boosted tree models, fitted on the
  five seasons before, give his chance of playing and his minutes from how
  often, how much and how recently he has played. Each side is made to add
  up to 240 minutes.
- **Player values** (`ml/player_values.py`). Two numbers per player: box
  score rates corrected by plus-minus, and a value learned from margins and
  minutes alone.
- **A final ridge** (`ml/lineup_model.py`) on the eight seasons before,
  which weighs those three views with the league's home edge and rest. Its
  error on those seasons is the spread that turns a margin into a
  probability.

Every setting is in `ml/lineup_config.py` with where it came from.

It was chosen in three steps. Settings were tuned on seasons up to 2011-12.
2012-13 to 2022-23 was the development test. Then the model was frozen, the
pass rule was written down (log loss better than `ridge-v2`, with a 95%
interval that excludes zero), and 2023-24 to 2026-12-28 was opened once:

| 4,171 games | lineup-v3 | ridge-v2 |
|---|---|---|
| Accuracy | 67.6% | 66.0% |
| Log loss | 0.5983 | 0.6133 |
| Brier score | 0.2062 | 0.2126 |
| Margin error | 10.98 | 11.21 |

The log loss difference is -0.0150, with an interval of -0.0196 to -0.0100.

That test gives both models every result up to the day before. The site
publishes up to a week ahead and grades a game on its first pick, so the
published record will be a little worse than the table. Replaying 40 dates
from those seasons, with everything from the date on removed, and predicting
the seven days from it (1,965 games) gave a log loss of 0.6017 against 0.6128
for `ridge-v2`, interval -0.0189 to -0.0031, and 67.3% of winners against
66.4%. The delay itself cost `lineup-v3` about 0.003 log loss.

Considered and rejected:

- **Reading injury reports.** Knowing exactly which rotation players appear
  would be worth another 0.005 log loss on 2012-13 to 2022-23 and 0.008 on
  the 4,171 games above (interval 0.0049 to 0.0110). That is an upper bound:
  it assumes every absence is known, and a report read at 6 AM, when the
  refresh runs, would capture only part of it. No source with reports from
  before past games is loaded, so it could not be fitted or tested.
- **The team ratings alone.** Simpler and much faster, and worse than the
  full model in ten of the eleven development seasons.
- **Saving the state between runs.** A run would take seconds instead of
  about a minute, but a corrected box score or a changed setting would leave
  a stale state behind without a sign.

## Consequences

The model needs every season since 1985-86, and player box scores since
1996-97. With a season missing it stops with an error naming the season
instead of predicting from less, and the refresh publishes the day's data
without new picks. CI's fixtures hold four seasons, so CI
tests it on a synthetic league and the real numbers are checked by
`full_warehouse` tests.

A run takes about a minute on the desktop that does the refresh, and a bit
over two minutes on a single core. The refresh allows the step 15 minutes.

The served numbers and the backtest come from the same code. A test rebuilds
the warehouse as it was on a past morning and requires the served picks to
equal the backtest's.

`ridge-v2` stays in `ml/ridge_v2.py` as the benchmark: `python -m
ml.backtest` scores both on the same games. The history keeps every
version's picks, and the track record shows each version apart, so the new
model starts with an empty record of its own.
