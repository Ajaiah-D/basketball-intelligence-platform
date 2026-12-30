"""Team strength in points, and the margin it predicts.

A Kalman filter keeps a rating and an uncertainty for each team. After a
date's games it moves each rating towards what happened, by more when the
rating is uncertain: early in a season, or for a team that has not played
much. Every game is described before any result of its own date is used.

`games` everywhere here is ml.lineup_model.load_games' frame: one row per
game, oldest first, with margin null for a game that has no result. Such a
game gets a prediction and counts for rest, and teaches the ratings nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml import lineup_config as cfg


@dataclass(frozen=True)
class FilterSettings:
    """How fast ratings may move. Variances are in points squared."""

    daily_drift: float  # added to each team's variance per day
    season_carry: float  # share of a rating kept over the summer
    season_drift: float  # variance added over the summer
    result_noise: float  # variance of one game's margin
    start_variance: float
    home_daily_drift: float
    home_season_drift: float


HOME_EDGE_START = 3.0
HOME_EDGE_START_VARIANCE = 1.0

# The ratings behind the predicted margin.
TEAM_FILTER = FilterSettings(
    daily_drift=0.0554,
    season_carry=0.690,
    season_drift=8.45,
    result_noise=140.0,
    start_variance=30.0,
    home_daily_drift=0.002,
    home_season_drift=0.3,
)
# A slower filter on raw margins, used only for its league home edge, which
# the final fit takes as a column of its own.
HOME_EDGE_FILTER = FilterSettings(
    daily_drift=0.05,
    season_carry=0.75,
    season_drift=12.0 * (1 - 0.75**2),
    result_noise=132.0,
    start_variance=12.0,
    home_daily_drift=0.0005,
    home_season_drift=0.1,
)


# -- shared by the date-by-date loops ---------------------------------------------


def day_numbers(dates: pd.Series) -> np.ndarray:
    """Dates as whole days, so subtracting two gives the days between them."""
    return dates.to_numpy("datetime64[D]").astype(np.int64)


def date_blocks(days: np.ndarray) -> Iterator[tuple[int, int]]:
    """(first row, row after the last) of each date, for sorted `days`."""
    if len(days) == 0:
        return
    edges = np.r_[0, np.flatnonzero(np.diff(days)) + 1, len(days)]
    yield from zip(edges[:-1].tolist(), edges[1:].tolist(), strict=True)


def season_years(seasons: pd.Series) -> np.ndarray:
    """'2026-27' -> 2026."""
    return seasons.str[:4].astype(int).to_numpy()


def rest_features(games: pd.DataFrame) -> pd.DataFrame:
    """Back-to-back and three-days-rested flags (0.0 or 1.0) for both sides,
    row for row with `games`. Games not played yet count: the second night
    of a back-to-back is one before the first night is played. A team's
    first game of a season is rested."""
    sides = pd.concat(
        [
            pd.DataFrame(
                {
                    "row": np.arange(len(games)),
                    "side": side,
                    "season": games["season"].to_numpy(),
                    "team": games[f"{side}_team_id"].to_numpy(),
                    "date": games["game_date"].to_numpy(),
                }
            )
            for side in ("home", "away")
        ],
        ignore_index=True,
    ).sort_values(["season", "team", "date"])
    days = sides.groupby(["season", "team"])["date"].diff().dt.days
    sides["b2b"] = days.eq(1).astype(float)
    sides["rested"] = (days.isna() | days.ge(3)).astype(float)
    out = pd.DataFrame(index=games.index)
    for side in ("home", "away"):
        part = sides[sides["side"] == side].sort_values("row")
        out[f"{side}_b2b"] = part["b2b"].to_numpy()
        out[f"{side}_rested"] = part["rested"].to_numpy()
    return out


# -- the ratings -------------------------------------------------------------------


def three_point_luck(games: pd.DataFrame) -> np.ndarray:
    """Points of each home margin that came from three-point shooting above
    or below the league's rate on earlier dates. 0 where either team's
    threes are unknown (no box score yet)."""
    made = games[["home_threes_made", "away_threes_made"]].to_numpy(float)
    tried = games[["home_threes_tried", "away_threes_tried"]].to_numpy(float)
    # Both columns must be known: one null make added to the running total
    # would turn the league rate, and every later game's luck, into NaN.
    known = ~(np.isnan(made) | np.isnan(tried)).any(axis=1)
    keep = 0.5 ** (1 / cfg.THREE_POINT_RATE_HALF_LIFE)
    luck = np.zeros(len(games))
    league_made = league_tried = 0.0
    for start, stop in date_blocks(day_numbers(games["game_date"])):
        rows = np.arange(start, stop)[known[start:stop]]
        if league_tried:
            extra_makes = made[rows, 0] - made[rows, 1]
            extra_tries = tried[rows, 0] - tried[rows, 1]
            luck[rows] = 3 * (extra_makes - league_made / league_tried * extra_tries)
        if len(rows):
            league_made = league_made * keep + made[rows].sum()
            league_tried = league_tried * keep + tried[rows].sum()
    return luck


def filter_ratings(
    games: pd.DataFrame, observed: np.ndarray, at_home: np.ndarray, settings: FilterSettings
) -> pd.DataFrame:
    """home_rating, away_rating and home_edge as they stood before each
    game's date. `observed` is the margin to learn from (null: no result),
    `at_home` 0.0 where the home edge does not apply."""
    ids, index = np.unique(
        np.r_[games["home_team_id"], games["away_team_id"]].astype(np.int64), return_inverse=True
    )
    home, away = index[: len(games)], index[len(games) :]
    days, years = day_numbers(games["game_date"]), season_years(games["season"])
    n = len(ids)
    teams = np.arange(n)
    # One state vector: every team's rating, then the league's home edge.
    state = np.zeros(n + 1)
    cov = np.eye(n + 1) * settings.start_variance
    state[n], cov[n, n] = HOME_EDGE_START, HOME_EDGE_START_VARIANCE

    out = np.empty((len(games), 3))
    previous: int | None = None  # the last date's first row
    for start, stop in date_blocks(days):
        if previous is not None and years[start] != years[previous]:
            state[:n] *= settings.season_carry
            cov[:n, :] *= settings.season_carry
            cov[:, :n] *= settings.season_carry
            cov[teams, teams] += settings.season_drift
            cov[n, n] += settings.home_season_drift
        elif previous is not None:
            gap = days[start] - days[previous]
            cov[teams, teams] += settings.daily_drift * gap
            cov[n, n] += settings.home_daily_drift * gap
        previous = start

        rows = slice(start, stop)
        out[rows, 0], out[rows, 1], out[rows, 2] = state[home[rows]], state[away[rows]], state[n]
        for i in range(start, stop):
            if np.isnan(observed[i]):
                continue
            h, a, edge = home[i], away[i], at_home[i]
            pull = cov[:, h] - cov[:, a] + edge * cov[:, n]
            spread = pull[h] - pull[a] + edge * pull[n] + settings.result_noise
            surprise = observed[i] - (state[h] - state[a] + edge * state[n])
            state += pull * (surprise / spread)
            cov -= np.outer(pull, pull / spread)
    return pd.DataFrame(out, columns=["home_rating", "away_rating", "home_edge"], index=games.index)


def league_home_edge(games: pd.DataFrame) -> np.ndarray:
    """The league's home edge in points before each date (HOME_EDGE_FILTER)."""
    margins = games["margin"].to_numpy(float)
    ratings = filter_ratings(games, margins, np.ones(len(games)), HOME_EDGE_FILTER)
    return ratings["home_edge"].to_numpy()


# -- the predicted margin ----------------------------------------------------------


def _fit_margin(X: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray]:
    """Ridge: (margin of two even, rested teams, weight per column)."""
    center, mean = X.mean(axis=0), y.mean()
    C = X - center
    weights = np.linalg.solve(
        C.T @ C + cfg.TEAM_MARGIN_ALPHA * np.eye(X.shape[1]), C.T @ (y - mean)
    )
    return float(mean - center @ weights), weights


def _home_trend(residuals: np.ndarray, days: np.ndarray, usable: np.ndarray) -> np.ndarray:
    """How far recent home sides beat or missed the fit, league-wide, before
    each date. The fit trains on twelve seasons, and the home edge moves
    faster than that."""
    shift = np.zeros(len(residuals))
    keep = 0.5 ** (1 / cfg.HOME_TREND_HALF_LIFE)
    total = weight = 0.0
    for start, stop in date_blocks(days):
        shift[start:stop] = total / (weight + cfg.HOME_TREND_PRIOR)
        new = residuals[start:stop][usable[start:stop]]
        fade = keep ** len(new)
        total, weight = total * fade + new.sum(), weight * fade + len(new)
    return shift


def team_margins(games: pd.DataFrame) -> np.ndarray:
    """The home margin the ratings and back-to-backs predict for each game.
    Each season is fitted on the twelve before it. NaN before there are
    enough rated seasons to fit on."""
    predicted = np.full(len(games), np.nan)
    luck = three_point_luck(games)  # from the first season loaded, before the cut below
    rated = season_years(games["season"]) >= int(cfg.FIRST_TEAM_SEASON[:4])
    if not rated.any():
        return predicted
    g = games[rated].reset_index(drop=True)
    years, days = season_years(g["season"]), day_numbers(g["game_date"])
    margin = g["margin"].to_numpy(float)
    at_home = 1.0 - g["is_neutral_site"].to_numpy(float)
    rest = rest_features(g)
    home_b2b, away_b2b = rest["home_b2b"].to_numpy(), rest["away_b2b"].to_numpy()

    # Rate teams on the margin they would have had with average shooting and
    # equal rest. The win bonus says that winning a close one means something.
    observed = (
        margin
        - cfg.THREE_POINT_LUCK_SHARE * luck[rated]
        + cfg.WIN_BONUS * np.sign(margin)
        - cfg.B2B_HOME_POINTS * home_b2b
        - cfg.B2B_AWAY_POINTS * away_b2b
    )
    ratings = filter_ratings(g, observed, at_home, TEAM_FILTER)
    X = np.column_stack([ratings["home_rating"] - ratings["away_rating"], home_b2b, away_b2b])

    played = ~np.isnan(margin)
    raw = np.full(len(g), np.nan)
    even = np.zeros(len(g))
    for year in range(years.min() + cfg.TEAM_MARGIN_WARMUP, years.max() + 1):
        train = played & (years < year) & (years >= year - cfg.TEAM_MARGIN_WINDOW)
        season = years == year
        if not train.any():
            continue
        intercept, weights = _fit_margin(X[train], margin[train])
        even[season] = intercept
        raw[season] = intercept + X[season] @ weights
    fitted = ~np.isnan(raw)
    shift = np.zeros(len(g))
    shift[fitted] = _home_trend((margin - raw)[fitted], days[fitted], played[fitted])
    # With no home side, the margin of two even teams is 0, not the home edge.
    predicted[rated] = raw + shift - (even + shift) * (1.0 - at_home)
    return predicted
