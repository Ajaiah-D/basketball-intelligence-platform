"""lineup-v3: expected lineups on top of team ratings.

For each game, the home side's advantage in points from three views: the
team ratings' predicted margin (ml/team_ratings.py), and the difference
between the two expected lineups under two player values (ml/lineups.py,
ml/player_values.py). A ridge fitted on the eight seasons before weighs them
together with the league's home edge and rest, and its error on those
seasons turns the margin into a win probability.

One code path serves and backtests. Games without a result get predictions
and count for rest, and nothing learns from them, so a backtest prediction
and a live one made the same morning are the same number.

It is refitted from scratch on every run, from the warehouse alone, and
keeps nothing between runs: a saved state could go stale without a sign.
"""

from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.linear_model import Ridge

from ml import lineup_config as cfg
from ml.lineups import (
    BOX_STATS,
    candidate_table,
    fit_availability,
    lineup_difference,
    share_minutes,
    side_index,
)
from ml.player_values import box_values, margin_values, on_court_values, sides_with_box
from ml.team_ratings import league_home_edge, rest_features, season_years, team_margins
from ml.train import RESULT_COLUMNS

log = logging.getLogger(__name__)

STACK_COLUMNS = [
    "team_margin",
    "on_court_diff",
    "margin_value_diff",
    "home_edge",
    "home_b2b",
    "away_b2b",
    "rested_diff",
]

# A finished season with more than this share of games missing a player box
# score is a loading fault, not a few late box scores.
MAX_MISSING_BOX_SHARE = 0.05


# -- reading the warehouse ---------------------------------------------------------

# The 0-0 finals are games that were never played (the same exclusion as
# mart_game_features). A game is neutral if either source says so: the
# results only know it when both teams are listed as away.
PLAYED_SQL = """
select f.season, f.game_id, f.game_date, f.home_team_id, f.away_team_id,
       f.is_neutral_site or coalesce(s.is_neutral_site, false) as is_neutral_site,
       cast(f.margin as double) as margin, f.home_won,
       h.three_pointers_made as home_threes_made,
       h.three_pointers_attempted as home_threes_tried,
       a.three_pointers_made as away_threes_made,
       a.three_pointers_attempted as away_threes_tried
from main_marts.fct_team_game f
left join (
    select game_id, bool_or(is_neutral_site) as is_neutral_site
    from main_staging.stg_schedule
    where is_regular_season and home_team_id <> 0 and away_team_id <> 0
    group by game_id
) s on s.game_id = f.game_id
left join main_staging.stg_team_game_logs h
  on h.game_id = f.game_id and h.team_id = f.home_team_id
left join main_staging.stg_team_game_logs a
  on a.game_id = f.game_id and a.team_id = f.away_team_id
where not (f.home_points = 0 and f.away_points = 0)
"""

# Games that have started or finished (gameStatus 2 or 3) with no result in
# the warehouse yet. They can't teach anything, but a team that played last
# night is on a back-to-back whether or not the score has arrived. A past
# game still marked as scheduled was postponed, and is left out.
AWAITING_RESULT_SQL = """
select season, game_id, game_date, home_team_id, away_team_id, is_neutral_site
from main_staging.stg_schedule s
where season = ? and game_status >= 2 and game_date <= ?
  and is_regular_season and home_team_id <> 0 and away_team_id <> 0
  and not exists (select 1 from main_marts.fct_team_game f where f.game_id = s.game_id)
"""

BOX_SQL = f"""
select player_id, team_id, game_id, minutes_played, plus_minus, {", ".join(BOX_STATS)}
from main_staging.stg_player_game_logs
where season >= ?
order by game_id, team_id, player_id
"""


def _refuse_duplicates(frame: pd.DataFrame, key: list[str], what: str) -> None:
    repeated = frame.duplicated(key)
    if repeated.any():
        example = frame.loc[repeated, key].iloc[0].to_dict()
        raise ValueError(f"{int(repeated.sum())} duplicate {what} in the warehouse, e.g. {example}")


def load_games(con, slate: pd.DataFrame | None = None, as_of: date | None = None) -> pd.DataFrame:
    """Every played game, plus `slate` (ml.predict.upcoming_slate's rows, one
    season) and the games up to `as_of` whose result has not arrived, both
    with a null margin. Oldest first."""
    games = con.execute(PLAYED_SQL).df()
    _refuse_duplicates(games, ["game_id"], "results")
    parts = [games]
    if slate is not None:
        season = slate["season"].iloc[0]
        waiting = con.execute(AWAITING_RESULT_SQL, [season, as_of or slate["game_date"].min()]).df()
        # The feed can repeat a row; only rows that disagree are an error.
        waiting = waiting[~waiting["game_id"].isin(slate["game_id"])].drop_duplicates()
        if len(waiting):
            log.warning("%d games have been played but have no result yet", len(waiting))
        parts += [part for part in (slate[waiting.columns], waiting) if len(part)]
    out = pd.concat([p.assign(game_date=pd.to_datetime(p["game_date"])) for p in parts])
    _refuse_duplicates(out, ["game_id"], "games in the schedule")
    return out.sort_values(["game_date", "game_id"], ignore_index=True)


def load_box(con, games: pd.DataFrame) -> pd.DataFrame:
    """Player box scores of the games that have a result."""
    box = con.execute(BOX_SQL, [cfg.FIRST_PLAYER_SEASON]).df()
    _refuse_duplicates(box, ["player_id", "game_id"], "player box scores")
    has_result = games.loc[games["margin"].notna(), "game_id"]
    box = box[box["game_id"].isin(has_result)].reset_index(drop=True)
    unknown = int(box["minutes_played"].isna().sum())
    if unknown:
        log.warning("%d player box scores have no minutes; they count as 0 minutes", unknown)
    return box


def load_birthdates(con) -> pd.Series:
    rows = con.execute("select player_id, birthdate from main_marts.mart_player_bio").df()
    if rows["birthdate"].isna().all():
        raise ValueError("lineup-v3 needs birthdates; main_marts.mart_player_bio has none")
    return pd.to_datetime(rows.drop_duplicates("player_id").set_index("player_id")["birthdate"])


def check_history(games: pd.DataFrame, first_predicted: str) -> None:
    """Refuse to predict `first_predicted` or later without the seasons the
    model learns from. Every window would silently shrink to what is there,
    and the result would look like a prediction."""
    if first_predicted < cfg.FIRST_PREDICTED_SEASON:
        raise ValueError(
            f"lineup-v3 predicts {cfg.FIRST_PREDICTED_SEASON} and later, not {first_predicted}"
        )
    have = set(season_years(games.loc[games["margin"].notna(), "season"]).tolist())
    need = range(int(cfg.FIRST_TEAM_SEASON[:4]), int(first_predicted[:4]))
    missing = [f"{y}-{(y + 1) % 100:02d}" for y in need if y not in have]
    if missing:
        raise ValueError(
            f"lineup-v3 needs every season from {cfg.FIRST_TEAM_SEASON} up to "
            f"{first_predicted}; the warehouse has no games for: {', '.join(missing)}"
        )


def check_box_scores(games: pd.DataFrame, table: pd.DataFrame, before: str) -> None:
    """The same for player box scores, in the seasons before `before`."""
    past = ((games["season"] < before) & games["margin"].notna()).to_numpy()
    lacking = pd.Series(~sides_with_box(table, len(games)))[past]
    share = lacking.groupby(games.loc[past, "season"].to_numpy()).mean()
    bad = share[share > MAX_MISSING_BOX_SHARE]
    if len(bad):
        raise ValueError(
            "lineup-v3 needs player box scores for every season from "
            f"{cfg.FIRST_PLAYER_SEASON}; too many are missing in: {', '.join(bad.index)}"
        )


# -- features ----------------------------------------------------------------------


def expected_minutes(table: pd.DataFrame, games: int) -> np.ndarray:
    """Each candidate's expected minutes, from what was known the day before."""
    chance = table["play_chance"].to_numpy(float)
    if_plays = table["minutes_if_plays"].to_numpy(float)
    return share_minutes(chance, if_plays, side_index(table), 2 * games)


def model_features(
    games: pd.DataFrame, box: pd.DataFrame, birthdates: pd.Series, first_predicted: str
) -> pd.DataFrame:
    """STACK_COLUMNS for every game from FIRST_PLAYER_SEASON on, beside its
    keys and result. Raises if the history can't support `first_predicted`."""
    check_history(games, first_predicted)
    team_margin = team_margins(games)
    recent = (games["season"] >= cfg.FIRST_PLAYER_SEASON).to_numpy()
    g = games[recent].reset_index(drop=True)

    table, players = candidate_table(g, box, birthdates)
    check_box_scores(g, table, first_predicted)
    table = fit_availability(table)
    on_court = on_court_values(g, table, box_values(g, table), len(players))
    from_margins = margin_values(g, table, len(players))
    lineups = lineup_difference(
        np.column_stack([on_court, from_margins]),
        expected_minutes(table, len(g)),
        side_index(table),
        len(g),
    )

    rest = rest_features(g)
    return g.assign(
        team_margin=team_margin[recent],
        on_court_diff=lineups[:, 0],
        margin_value_diff=lineups[:, 1],
        home_edge=league_home_edge(g),
        home_b2b=rest["home_b2b"],
        away_b2b=rest["away_b2b"],
        rested_diff=rest["home_rested"] - rest["away_rested"],
    )


# -- the final fit -----------------------------------------------------------------


def predict_season(features: pd.DataFrame, season: str) -> pd.DataFrame:
    """Every game of `season` with predicted_margin and win_probability,
    fitted on the eight seasons before it and nothing from it."""
    years = season_years(features["season"])
    year = int(season[:4])
    first_fitted = int(cfg.FIRST_PLAYER_SEASON[:4]) + cfg.UNFITTED_SEASONS
    train = features[
        (years < year)
        & (years >= max(first_fitted, year - cfg.STACK_WINDOW))
        & features["margin"].notna()
    ]
    rows = features[years == year]
    # A hole here must stop the run. Filled with 0 it would read as "even
    # teams" and publish a confident-looking pick.
    for part in (train, rows):
        holes = part[STACK_COLUMNS].isna().any()
        if part.empty or holes.any():
            raise ValueError(
                f"lineup-v3 can't predict {season}: missing {list(holes[holes].index)}"
            )

    X = train[STACK_COLUMNS].to_numpy(float)
    center, scale = X.mean(axis=0), X.std(axis=0) + 1e-9
    y = train["margin"].to_numpy(float)
    model = Ridge(alpha=cfg.STACK_ALPHA).fit((X - center) / scale, y)
    error = (y - model.predict((X - center) / scale)).std()
    margin = model.predict((rows[STACK_COLUMNS].to_numpy(float) - center) / scale)
    return rows.assign(predicted_margin=margin, win_probability=norm.cdf(margin / error))


def predict_slate(con, slate: pd.DataFrame, as_of: date | None = None) -> pd.DataFrame:
    """`slate` with predicted_margin and win_probability, from every result
    in the warehouse. `slate` is ml.predict.upcoming_slate's rows."""
    seasons = slate["season"].unique()
    # Seasons are months apart, so a one-week slate can't hold two.
    if len(seasons) != 1:
        raise ValueError(f"expected one season in the slate window, got {list(seasons)}")
    games = load_games(con, slate, as_of)
    newest = games.loc[games["margin"].notna(), "game_date"].max()
    if as_of is not None and newest > pd.Timestamp(as_of):
        raise ValueError(f"the warehouse has results from {newest:%Y-%m-%d}, after {as_of}")
    features = model_features(games, load_box(con, games), load_birthdates(con), seasons[0])
    out = predict_season(features, seasons[0]).set_index("game_id")
    columns = ["predicted_margin", "win_probability"]
    return slate.join(out.loc[slate["game_id"], columns], on="game_id")


def backtest(con, start_season: str = cfg.FIRST_PREDICTED_SEASON) -> pd.DataFrame:
    """Every played game from `start_season` on, predicted from the results
    before its date with weights from the seasons before its own. The same
    columns as ml.train.walk_forward, so ml.train.evaluate scores it."""
    games = load_games(con)
    features = model_features(games, load_box(con, games), load_birthdates(con), start_season)
    seasons = sorted(s for s in features["season"].unique() if s >= start_season)
    out = pd.concat([predict_season(features, s) for s in seasons], ignore_index=True)
    return out[RESULT_COLUMNS]
