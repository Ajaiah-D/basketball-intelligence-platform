"""Assemble the model matrix: the dbt feature mart joined to Elo, and the
same rest and form features worked out forward for games not played yet."""

from __future__ import annotations

from bisect import bisect_left

import numpy as np
import pandas as pd

from ml.elo import compute_elo

FEATURE_COLUMNS = [
    "home_elo_pre",
    "away_elo_pre",
    "elo_diff",
    "home_season_margin",
    "away_season_margin",
    "home_season_win_pct",
    "away_season_win_pct",
    "home_last5_margin",
    "away_last5_margin",
    "home_last10_margin",
    "away_last10_margin",
    "home_days_rest",
    "away_days_rest",
    "home_back_to_back",
    "away_back_to_back",
    "home_games_played",
    "away_games_played",
    "is_neutral_site",
]


def load_played_games(con) -> pd.DataFrame:
    """Every played game, oldest first, in the shape compute_elo and
    current_ratings take: game_id, season, game_date, home_team_id,
    away_team_id, home_won and is_neutral_site.

    The same no-contest exclusion as mart_game_features.sql's valid_games
    CTE: a cancelled game recorded as a 0-0 final must not feed Elo either.
    is_neutral_site is there so Elo can drop the home-court term for the
    games fct_team_game flagged as neutral.
    """
    return con.execute(
        """
        select game_id, season, game_date, home_team_id, away_team_id,
               home_won, is_neutral_site
        from main_marts.fct_team_game
        where not (home_points = 0 and away_points = 0)
        order by game_date, game_id
        """
    ).df()


def build_feature_frame(con) -> pd.DataFrame:
    """One row per game: features, plus margin and home_won as targets."""
    features = con.execute(
        "select * from main_marts.mart_game_features order by game_date, game_id"
    ).df()
    elo = compute_elo(load_played_games(con))
    merged = features.merge(elo, on="game_id", how="left")
    merged["elo_diff"] = merged["home_elo_pre"] - merged["away_elo_pre"]
    for column in ("home_days_rest", "away_days_rest"):
        merged[column] = pd.to_numeric(merged[column], errors="coerce")
    return merged


# -- features for games not played yet -------------------------------------------
#
# mart_game_features is built from played games, so a scheduled game has no
# row there. forward_features works the same rest and form columns out for
# a slate of scheduled games, to the mart's exact definitions (the parity
# test in tests/test_forward_features.py holds it to them):
#
# - Within a season, per team, in (game_date, game_id) order, as the mart's
#   windows partition and order.
# - days_rest: days since the team's previous game that season, null for
#   its first (no cap, as in the mart). back_to_back: days_rest = 1, false
#   when days_rest is null.
# - games_played, season margin and win pct, last-5 and last-10 margin:
#   over the team's earlier played games that season, so 0 games and null
#   averages before its first.

REST_COLUMNS = [
    "home_days_rest",
    "away_days_rest",
    "home_back_to_back",
    "away_back_to_back",
]

FORM_COLUMNS = [
    "home_season_margin",
    "away_season_margin",
    "home_season_win_pct",
    "away_season_win_pct",
    "home_last5_margin",
    "away_last5_margin",
    "home_last10_margin",
    "away_last10_margin",
    "home_games_played",
    "away_games_played",
]


def load_played_results(con) -> pd.DataFrame:
    """Every played game with its result, oldest first: game_id, season,
    game_date, home_team_id, away_team_id, margin (home) and home_won. The
    same no-contest exclusion as load_played_games and the mart."""
    return con.execute(
        """
        select game_id, season, game_date, home_team_id, away_team_id,
               margin, home_won
        from main_marts.fct_team_game
        where not (home_points = 0 and away_points = 0)
        order by game_date, game_id
        """
    ).df()


def _sides(games: pd.DataFrame, results: bool) -> pd.DataFrame:
    """Two rows per game, one per team (the mart's `long` CTE), sorted by
    season, team, date and game."""
    cols = ["game_id", "season", "game_date"]
    home = games[cols].assign(team_id=games["home_team_id"].to_numpy(), at_home=True)
    away = games[cols].assign(team_id=games["away_team_id"].to_numpy(), at_home=False)
    if results:
        home = home.assign(
            team_margin=games["margin"].to_numpy(dtype=float),
            team_won=games["home_won"].to_numpy(dtype=bool),
        )
        away = away.assign(
            team_margin=-games["margin"].to_numpy(dtype=float),
            team_won=~games["home_won"].to_numpy(dtype=bool),
        )
    out = pd.concat([home, away], ignore_index=True)
    out["game_date"] = pd.to_datetime(out["game_date"]).dt.normalize()
    out["game_id"] = out["game_id"].astype(str)
    return out.sort_values(["season", "team_id", "game_date", "game_id"], ignore_index=True)


def _mean(values: np.ndarray) -> float:
    return float(values.mean()) if len(values) else np.nan


def forward_features(played: pd.DataFrame, slate: pd.DataFrame) -> pd.DataFrame:
    """REST_COLUMNS and FORM_COLUMNS for each game in `slate`, keyed by
    game_id, to mart_game_features's definitions.

    `played` is load_played_results' shape; `slate` needs game_id, season,
    game_date, home_team_id and away_team_id. Only games before each slate
    game count (an earlier game that season, in (game_date, game_id) order).

    Rest counts the slate's own earlier games as well as played ones: a
    team playing tomorrow and the day after is on a back-to-back in the
    second game though the first isn't played yet. Form counts played games
    only, so for a game several days out it is the latest known form, not
    the form the team will carry into that game (results in between are
    unknown). In a backtest, giving it every game before the slate's day
    reproduces the mart exactly.
    """
    if slate.empty:
        return pd.DataFrame(columns=["game_id", *REST_COLUMNS, *FORM_COLUMNS])
    history: dict[tuple, tuple[list, np.ndarray, np.ndarray]] = {}
    for key, group in _sides(played, results=True).groupby(["season", "team_id"], sort=False):
        history[key] = (
            list(zip(group["game_date"], group["game_id"], strict=True)),
            group["team_margin"].to_numpy(dtype=float),
            group["team_won"].to_numpy(dtype=float),
        )

    sides = _sides(slate, results=False)
    # The team's previous game in the slate itself, that season.
    sides["prev_scheduled"] = sides.groupby(["season", "team_id"])["game_date"].shift(1)

    out = []
    for row in sides.itertuples(index=False):
        keys, margins, wins = history.get((row.season, row.team_id), ([], np.empty(0), np.empty(0)))
        n = bisect_left(keys, (row.game_date, row.game_id))
        previous = [d for d in (keys[n - 1][0] if n else None, row.prev_scheduled) if pd.notna(d)]
        rest = (row.game_date - max(previous)).days if previous else None
        out.append(
            {
                "game_id": row.game_id,
                "at_home": row.at_home,
                "games_played": n,
                "season_margin": _mean(margins[:n]),
                "season_win_pct": _mean(wins[:n]),
                "last5_margin": _mean(margins[max(0, n - 5) : n]),
                "last10_margin": _mean(margins[max(0, n - 10) : n]),
                "days_rest": rest,
                "back_to_back": rest == 1,
            }
        )
    per_side = pd.DataFrame(out)
    per_side["days_rest"] = per_side["days_rest"].astype("Int64")
    columns = [c for c in per_side.columns if c not in ("game_id", "at_home")]

    def side(at_home: bool, prefix: str) -> pd.DataFrame:
        part = per_side[per_side["at_home"] == at_home]
        return part.set_index("game_id")[columns].add_prefix(prefix)

    features = side(True, "home_").join(side(False, "away_"), how="inner")
    features = features.reset_index()
    return features[["game_id", *REST_COLUMNS, *FORM_COLUMNS]]
