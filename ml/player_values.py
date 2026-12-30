"""What each player is worth, in points per 48 minutes, before each game.

Two numbers, from different evidence:

- on-court value: box-score rates weighted by how much each stat has moved
  real margins, then corrected by his own plus-minus once his team-mates and
  opponents are accounted for.
- margin value: a rating per player learned from final margins and minutes
  alone, the same way ml/team_ratings.py rates teams.

They are separate from ml/player_impact.py, which rates whole seasons for
the Arcade. `table` is ml.lineups' candidate table throughout; every value
in a row uses games before that row's date only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from ml import lineup_config as cfg
from ml.lineups import BOX_STATS, lineup_difference, share_minutes, side_index
from ml.team_ratings import date_blocks, day_numbers, season_years

# The margin value's settings (points squared for the variances).
MARGIN_START_VARIANCE = 3.0
MARGIN_DAILY_DRIFT = 0.002
MARGIN_RESULT_NOISE = 125.0
MARGIN_SEASON_CARRY = 0.9
MARGIN_NEWCOMER_VALUE = -1.5  # points per 48: a new player is a bit below average
MARGIN_HOME_EDGE_START = 3.0
MARGIN_HOME_SEASON_DRIFT = 0.1
MARGIN_FORGET_DAYS = 500  # a player unseen this long is dropped at a season's start


# -- box value ---------------------------------------------------------------------


def _excess(table: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(each stat's total above a league-average player's in the same
    minutes, those minutes)."""
    minutes = table["sum_minutes"].to_numpy(float)
    totals = table[[f"sum_{s}" for s in BOX_STATS]].to_numpy(float)
    league = table[[f"league_{s}" for s in BOX_STATS]].to_numpy(float)
    return totals - minutes[:, None] * league, minutes


def relative_rates(table: pd.DataFrame) -> np.ndarray:
    """Per-48 box rates relative to the league, one column per BOX_STATS.
    Mixed with RATE_PRIOR_MINUTES of an average newcomer's rates, so a
    player with few minutes looks like one until he shows otherwise."""
    excess, minutes = _excess(table)
    last = int(cfg.NEWCOMER_LAST_SEASON[:4]) - int(cfg.FIRST_PLAYER_SEASON[:4])
    new = (
        (table["season"].to_numpy() <= last)
        & (table["career_games"].to_numpy() < cfg.NEWCOMER_GAMES)
        & (minutes > 0)
    )
    if not new.any():
        raise ValueError(f"no newcomers up to {cfg.NEWCOMER_LAST_SEASON} to set the prior from")
    newcomer = 48 * excess[new].sum(axis=0) / minutes[new].sum()
    prior = cfg.RATE_PRIOR_MINUTES
    return (48 * excess + prior * newcomer) / (minutes + prior)[:, None]


def box_values(games: pd.DataFrame, table: pd.DataFrame) -> np.ndarray:
    """Points per 48 from box rates: each season's weights are a ridge of
    margins on lineup totals over the eight seasons before it.

    The training lineups use the rotation players who really played, with
    their expected minutes. That is hindsight, but only about seasons that
    are over: it ties the weights to the players who produced the margin
    rather than to who was expected. The season being predicted never uses
    it."""
    rates = relative_rates(table)
    side = side_index(table)
    if_plays = table["minutes_if_plays"].to_numpy(float)
    chance = np.where(
        if_plays >= cfg.ROTATION_MINUTES,
        table["played"].to_numpy(float),
        table["play_chance"].to_numpy(float),
    )
    minutes = share_minutes(chance, if_plays, side, 2 * len(games))
    lineups = lineup_difference(rates, minutes, side, len(games))

    margin = games["margin"].to_numpy(float)
    game_season = season_years(games["season"]) - int(cfg.FIRST_PLAYER_SEASON[:4])
    usable = ~np.isnan(margin) & sides_with_box(table, len(games))
    row_season = table["season"].to_numpy()
    value = np.zeros(len(table))
    for season in range(cfg.UNFITTED_SEASONS, game_season.max() + 1):
        train = usable & (game_season < season) & (game_season >= season - cfg.BOX_VALUE_WINDOW)
        scale = lineups[train].std(axis=0) + 1e-9
        fit = Ridge(alpha=cfg.BOX_VALUE_ALPHA).fit(lineups[train] / scale, margin[train])
        now = row_season == season
        value[now] = rates[now] @ (fit.coef_ / scale)
    return value


def sides_with_box(table: pd.DataFrame, games: int) -> np.ndarray:
    """Per game, whether both sides have a player box score."""
    played = np.bincount(side_index(table), table["played"].to_numpy(float), 2 * games) > 0
    return played[0::2] & played[1::2]


# -- on-court value ----------------------------------------------------------------


def on_court_values(
    games: pd.DataFrame, table: pd.DataFrame, box_value: np.ndarray, players: int
) -> np.ndarray:
    """The box value corrected by plus-minus.

    After each game a player is credited with his plus-minus minus what the
    others on the floor were worth going in: his four team-mates, the five
    opponents and the home edge, each at the average of his side weighted by
    minutes. The credits fade with ON_COURT_HALF_LIFE, and the box value
    counts as ON_COURT_PRIOR_MINUTES of evidence beside them."""
    credit, weight = np.zeros(players), np.zeros(players)
    updated = np.zeros(players)
    player, side = table["player"].to_numpy(), table["side"].to_numpy()
    played = table["played"].to_numpy() == 1
    floor_time = table["minutes"].to_numpy(float) / 48
    plus_minus = table["plus_minus"].to_numpy(float)
    first = np.searchsorted(table["game"].to_numpy(), np.arange(len(games) + 1))
    days = day_numbers(games["game_date"])
    prior = cfg.ON_COURT_PRIOR_MINUTES

    value = np.zeros(len(table))
    for start, stop in date_blocks(days):
        day, rows = days[start], slice(first[start], first[stop])
        p = player[rows]
        fade = 0.5 ** ((day - updated[p]) / cfg.ON_COURT_HALF_LIFE)
        value[rows] = (credit[p] * fade + prior * box_value[rows]) / (weight[p] * fade + prior)
        for i in range(start, stop):
            g = slice(first[i], first[i + 1])
            on = played[g]
            if not on.any():
                continue
            home, time = side[g] > 0, floor_time[g]
            worth = value[g] * time
            home_worth, away_worth = worth[home].sum(), worth[~home].sum()
            home_time, away_time = time[home].sum(), time[~home].sum()
            mates = np.where(home, home_worth, away_worth) - worth
            mates_time = np.where(home, home_time, away_time) - time
            rivals = np.where(home, away_worth, home_worth)
            rivals_time = np.where(home, away_time, home_time)
            others = (
                4 * mates / np.maximum(mates_time, 1)
                - 5 * rivals / np.maximum(rivals_time, 1)
                + cfg.ON_COURT_HOME_EDGE * side[g]
            )
            earned = plus_minus[g] - time * others
            who = player[g][on]
            old = fade[first[i] - first[start] : first[i + 1] - first[start]][on]
            credit[who] = credit[who] * old + 48 * earned[on]
            weight[who] = weight[who] * old + 48 * time[on]
            updated[who] = day
    return value


# -- margin value ------------------------------------------------------------------


def _slots_needed(table: pd.DataFrame) -> int:
    """Room for every player the filter can hold at once. Someone unseen for
    MARGIN_FORGET_DAYS is dropped at the next season's start, so nobody is
    held who was not on a roster in the last three seasons."""
    by_season = table.groupby("season")["player"].unique()
    windows = [
        len(np.unique(np.concatenate(by_season.loc[s - 2 : s].tolist()))) for s in by_season.index
    ]
    return max(windows, default=0)


def margin_values(games: pd.DataFrame, table: pd.DataFrame, players: int) -> np.ndarray:
    """A rating per player from margins and minutes played, no box score and
    no plus-minus: a Kalman filter whose state is every active player's
    value, with each game a sum of values weighted by minutes."""
    player, game, side = (table[c].to_numpy() for c in ("player", "game", "side"))
    share = table["minutes"].to_numpy(float) / 48
    first = np.searchsorted(game, np.arange(len(games) + 1))
    days, years = day_numbers(games["game_date"]), season_years(games["season"])
    margin = games["margin"].to_numpy(float)
    usable = ~np.isnan(margin) & sides_with_box(table, len(games))

    size = _slots_needed(table) + 1
    slot = np.full(players, -1)  # where each player sits in the state
    owner = np.full(size, -1)  # and who sits in each place; 0 is the home edge
    last_played = np.zeros(size)
    free = list(range(size - 1, 0, -1))
    state, cov = np.zeros(size), np.zeros((size, size))
    state[0], cov[0, 0] = MARGIN_HOME_EDGE_START, 1.0

    value = np.zeros(len(table))
    previous: int | None = None
    for start, stop in date_blocks(days):
        day = days[start]
        if previous is not None and years[start] != years[previous]:
            unseen = (owner >= 0) & (day - last_played > MARGIN_FORGET_DAYS)
            for place in np.flatnonzero(unseen).tolist():
                slot[owner[place]] = -1
                owner[place] = -1
                cov[place] = 0
                cov[:, place] = 0
                free.append(place)
            held = np.flatnonzero(owner >= 0)
            carry = MARGIN_SEASON_CARRY
            state[held] = MARGIN_NEWCOMER_VALUE + (state[held] - MARGIN_NEWCOMER_VALUE) * carry
            cov[held] *= carry
            cov[:, held] *= carry
            cov[held, held] += MARGIN_START_VARIANCE * (1 - carry**2)
            cov[0, 0] += MARGIN_HOME_SEASON_DRIFT
        elif previous is not None:
            held = np.flatnonzero(owner >= 0)
            cov[held, held] += MARGIN_DAILY_DRIFT * (day - days[previous])
        previous = start

        rows = slice(first[start], first[stop])
        p = player[rows]
        for new in np.unique(p[slot[p] < 0]):
            place = free.pop()
            slot[new] = place
            owner[place] = new
            state[place] = MARGIN_NEWCOMER_VALUE
            cov[place, place] = MARGIN_START_VARIANCE
            last_played[place] = day
        value[rows] = state[slot[p]]

        learn = np.flatnonzero(usable[start:stop])
        if len(learn) == 0:
            continue
        design = np.zeros((stop - start, size))
        design[:, 0] = 1
        np.add.at(design, (game[rows] - start, slot[p]), side[rows] * share[rows])
        design = design[learn]
        last_played[slot[p[share[rows] > 0]]] = day
        used = np.flatnonzero(design.any(axis=0))
        X = design[:, used]
        cross = cov[:, used] @ X.T
        spread = X @ cross[used] + MARGIN_RESULT_NOISE * np.eye(len(learn))
        gain = np.linalg.solve(spread, cross.T).T
        state += gain @ (margin[start:stop][learn] - X @ state[used])
        cov -= cross @ gain.T
    return value
