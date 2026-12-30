"""ridge-v2, the model lineup-v3 replaced: a ridge on Elo, back-to-backs and
recent form. It served from 2026-12-01 until lineup-v3 took over.

Nothing publishes with it any more. It stays as the benchmark a newer model
has to beat (python -m ml.backtest), and it needs one season of history
where lineup-v3 needs every season since 1985-86.
"""

from __future__ import annotations

import pandas as pd
from sklearn.linear_model import Ridge

from ml.elo import BASE_RATING, current_ratings
from ml.features import (
    build_feature_frame,
    forward_features,
    load_played_games,
    load_played_results,
)
from ml.train import margin_to_win_probability, walk_forward

# The columns ridge-v2 is fit on and served with. A scheduled
# game has no mart_game_features row, so its features are worked out
# forward: Elo from ml.elo.current_ratings, rest and form from
# ml.features.forward_features, which reproduces the mart's definitions
# exactly (tests/test_forward_features.py). Form is the latest known as of
# the run, so for a game several days out it is the team's form now, not
# what it will be by tip-off; rest counts the slate's own earlier games, so
# the second night of a back-to-back is one even before the first is played.
#
# Chosen by walk-forward (ml.train.walk_forward, Ridge(), from 2005-06,
# 25,571 games through 2026-11-30), measured 2026-12-01:
#
#   columns (home and away of each)                     acc     Brier    MAE
#   Elo only (ridge-v1)                                 0.6557  0.21427  10.092
#   Elo + days_rest + back_to_back                      0.6585  0.21338  10.051
#   Elo + back_to_back                                  0.6588  0.21335  10.049
#   Elo + days_rest + b2b + season + last10 margin      0.6625  0.21213  10.002
#   Elo + b2b + season + last10 margin (SERVED)         0.6620  0.21210  10.001
#   Elo + b2b + season + last10 margin + win pct        0.6647  0.21191   9.995
#   all 17 (every feature but is_neutral_site)          0.6644  0.21195   9.996
#
# Adding last5 margin or games played to the days_rest + b2b + season +
# last10 set left Brier at 0.2121 (4 places).
#
# days_rest, last5 margin and games played add nothing over back_to_back,
# season margin and last-10 margin, so they are left out. Season win pct is
# the one column that helps on the whole backtest (Brier -0.0002), and it is
# left out on purpose: before a team's first game it is null, the matrix
# fills nulls with 0, and a 0 win pct means "winless", not "unknown" (a null
# margin filled with 0 is neutral). It fits to about -6 points per unit for
# the home side, so a team's first game against one that has played is
# skewed by about 3 points: on those 80 games the backtest's Brier goes from
# 0.229 to 0.247, and on the 2026-27 games so far from 0.2145 to 0.2179.
# Adding it needs its own null handling (0.5 instead of 0 scored 0.21188),
# in training and serving alike.
#
# is_neutral_site is deliberately NOT here, even though upcoming_slate()
# selects it. Do not re-add it without reading this: the flag means two
# different things in the two places it comes from. fct_team_game's
# is_neutral_site is a heuristic - true only when the source marks BOTH
# teams away in the matchup string - which fires on 10 of 52,848
# historical games and is known to miss the 2020 Orlando bubble and most
# international games. stg_schedule's is_neutral_site is the schedule
# feed's own explicit isNeutral field, a different signal, true for 3 of
# the 1,206 games in the 2026-27 schedule. Training a coefficient on the
# first definition (10 positive examples - essentially noise; it fits to
# roughly -3 points) and applying it to the second is incoherent, and
# would hand a fabricated three-point adjustment to whichever future
# games the feed happens to flag. Reconciling the two definitions across
# the two dbt models is real work and has not been done; until it is, the
# model neither fits nor serves this column. Backtest confirms dropping
# it costs nothing (Brier identical to four decimal places).
SERVED_COLUMNS = [
    "home_elo_pre",
    "away_elo_pre",
    "elo_diff",
    "home_back_to_back",
    "away_back_to_back",
    "home_season_margin",
    "away_season_margin",
    "home_last10_margin",
    "away_last10_margin",
]


def slate_features(con, slate: pd.DataFrame) -> pd.DataFrame:
    """`slate` (upcoming_slate's rows, one season) with every column the
    model could be served: Elo, and ml.features' REST_COLUMNS and
    FORM_COLUMNS worked out forward from the played games so far."""
    # Seasons don't overlap and there is a months-long gap between them, so
    # the 7-day slate window always falls inside exactly one season in
    # practice - this is not expected to ever fire, but if the schedule ever
    # did span two seasons in one window, taking the first would silently
    # rate the second season's games against the wrong target season's
    # regression.
    target_seasons = slate["season"].unique()
    if len(target_seasons) != 1:
        raise ValueError(f"expected one season in the slate window, got {target_seasons!r}")
    target_season = target_seasons[0]

    # Elo is carried forward by ml.elo.current_ratings(): each team's actual
    # current rating (post-last-game, and correctly regressed toward the
    # mean if the target season hasn't started yet - e.g. opening night,
    # when compute_elo's own season-transition regression never fires
    # because it only runs while processing a row FROM the new season).
    latest_elo = current_ratings(load_played_games(con), target_season)
    rows = slate.copy()
    rows["game_id"] = rows["game_id"].astype(str)
    rows["home_elo_pre"] = rows["home_team_id"].map(latest_elo).fillna(BASE_RATING)
    rows["away_elo_pre"] = rows["away_team_id"].map(latest_elo).fillna(BASE_RATING)
    rows["elo_diff"] = rows["home_elo_pre"] - rows["away_elo_pre"]

    # Rest and form are per season, so only this season's games matter.
    played = load_played_results(con)
    played = played[played["season"] == target_season]
    return rows.merge(forward_features(played, rows), on="game_id", how="left")


def predict_slate(con, slate: pd.DataFrame) -> pd.DataFrame:
    """`slate` with predicted_margin and win_probability, as ridge-v2 served
    them: fitted on every played game, with SERVED_COLUMNS in the fit and at
    serving alike. An earlier version fit on all 18 columns and zeroed the 14
    it could not compute at serve time, which feeds the coefficients an input
    they were not fitted on (walk-forward from 2005-06: Brier 0.2166 against
    0.2142). Nulls are filled with 0 in both, as walk_forward does."""
    history = build_feature_frame(con)
    X_train = history[SERVED_COLUMNS].astype(float).fillna(0.0)
    model = Ridge().fit(X_train, history["margin"].astype(float))
    rows = slate_features(con, slate)
    margin = model.predict(rows[SERVED_COLUMNS].astype(float).fillna(0.0))
    return rows.assign(predicted_margin=margin, win_probability=margin_to_win_probability(margin))


def backtest(con, start_season: str) -> pd.DataFrame:
    """ml.train.walk_forward with ridge-v2's columns."""
    return walk_forward(build_feature_frame(con), Ridge, start_season, SERVED_COLUMNS)
