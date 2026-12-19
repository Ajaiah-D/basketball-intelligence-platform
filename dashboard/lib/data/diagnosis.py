"""The numbers behind the diagnosis views: each team's profile of league
ranks, the rotation behind it (the player breakdown), one player's
percentiles, and the player scatter's and compare's sources.

The three marts these read (mart_team_profile, mart_player_percentiles,
mart_player_defense) are newer than some published warehouses, so a page
checks profile_available() before calling anything else here.
league_player_rows() needs only mart_player_season and works on any
warehouse: its defense and fouls-drawn columns come back null where the
warehouse lacks the defense or scoring mart or one of their columns. The
Compare tab needs just the percentiles mart
(percentiles_available()).
"""

from __future__ import annotations

import pandas as pd

from .advanced import _columns
from .core import objects_exist, q

PROFILE_MARTS = (
    "main_marts.mart_team_profile",
    "main_marts.mart_player_percentiles",
    "main_marts.mart_player_defense",
)

# The rotation: players with this many games for the team, once the
# season has run long enough (rotation_min_games).
ROTATION_MIN_GAMES = 10


def profile_available() -> bool:
    """Whether the warehouse has all three diagnosis marts. A warehouse
    published before them has none, and the pages show a notice instead."""
    return objects_exist(*PROFILE_MARTS)


def percentiles_available() -> bool:
    """Whether the warehouse has mart_player_percentiles, the only mart the
    Players page's Compare tab needs."""
    return objects_exist("main_marts.mart_player_percentiles")


def rotation_min_games(season: str) -> int:
    """The games for the team a player needs to be in the rotation in
    `season`: ROTATION_MIN_GAMES, or the season's leaderboard cut when that
    is lower. A week into a season nobody has 10 games, so the cut scales
    with the schedule the same way qualification does
    (mart_player_percentiles.qualification_games, the qualification_games
    macro). A season with no players keeps the full cut."""
    df = q(
        """
        select least(?, max(qualification_games)) as games
        from main_marts.mart_player_percentiles
        where season = ?
        """,
        (ROTATION_MIN_GAMES, season),
    )
    games = df["games"].iloc[0] if len(df) else None
    return ROTATION_MIN_GAMES if pd.isna(games) else int(games)


def team_profile(season: str) -> pd.DataFrame:
    """Every team in `season` with each profile stat, its league rank
    (`<stat>_rank`, 1 = best) and percentile (`<stat>_pctile`)."""
    return q(
        """
        select *
        from main_marts.mart_team_profile
        where season = ?
        order by team_abbreviation
        """,
        (season,),
    )


def team_drivers(season: str, team: str) -> pd.DataFrame:
    """The team's rotation in `season` (rotation_min_games(season)+ games
    for it), most minutes first, with every measure diagnosis.AREAS reads.

    Games, minutes and the three-point volume and accuracy are the player's
    stint with this team (mart_player_team_season); team_three_pa_share is
    his share of the team's three-point attempts that season, out of every
    player who took one for it. The other rates are his whole season
    (mart_player_season), so a traded player's include his other team.
    The on/off estimate and fouls come from mart_player_defense.

    Each measure also has `<measure>_league_median`, the same on every row:
    the median over that season's qualified players
    (mart_player_percentiles.is_qualified), over their season values.
    """
    return q(
        """
        with stints as (
            select *
            from main_marts.mart_player_team_season
            where season = ? and team_abbreviation = ?
        ),

        team_threes as (
            select sum(tpa_total) as team_tpa
            from stints
        ),

        -- The stint mart has per-game minutes only; the total is summed
        -- from the same game logs it is built from.
        stint_minutes as (
            select player_id, team_id, sum(minutes_played) as minutes
            from main_staging.stg_player_game_logs
            where season = ? and team_abbreviation = ?
            group by player_id, team_id
        ),

        qualified as (
            select s.*, d.def_on_minus_off, d.fouls_per_36
            from main_marts.mart_player_percentiles p
            join main_marts.mart_player_season s
              on s.season = p.season and s.player_id = p.player_id
            left join main_marts.mart_player_defense d
                   on d.season = p.season and d.player_id = p.player_id
            where p.season = ? and p.is_qualified
        ),

        medians as (
            select
                median(true_shooting_pct)      as true_shooting_pct_league_median,
                median(usage_pct)              as usage_pct_league_median,
                median(three_pa_per_game)      as three_pa_per_game_league_median,
                median(fg3_pct)                as fg3_pct_league_median,
                median(turnover_pct)           as turnover_pct_league_median,
                median(offensive_rebound_pct)  as offensive_rebound_pct_league_median,
                median(defensive_rebound_pct)  as defensive_rebound_pct_league_median,
                median(free_throw_rate)        as free_throw_rate_league_median,
                median(assist_pct)             as assist_pct_league_median,
                median(steal_pct)              as steal_pct_league_median,
                median(block_pct)              as block_pct_league_median,
                median(def_on_minus_off)       as def_on_minus_off_league_median,
                median(fouls_per_36)           as fouls_per_36_league_median
            from qualified
        )

        select
            st.player_id,
            st.player_name                                   as player,
            s.team_label,
            st.games_played,
            m.minutes,
            st.minutes_per_game,
            st.three_pa_per_game,
            st.fg3_pct,
            round(st.tpa_total / nullif(tt.team_tpa, 0), 3)   as team_three_pa_share,
            s.true_shooting_pct,
            s.usage_pct,
            s.turnover_pct,
            s.offensive_rebound_pct,
            s.defensive_rebound_pct,
            s.free_throw_rate,
            s.assist_pct,
            s.steal_pct,
            s.block_pct,
            d.on_court_def_rating,
            d.est_off_court_def_rating,
            d.def_on_minus_off,
            d.fouls_per_36,
            p.is_qualified,
            p.true_shooting_pct_pctile,
            p.usage_pct_pctile,
            p.turnover_pct_pctile,
            p.offensive_rebound_pct_pctile,
            p.defensive_rebound_pct_pctile,
            p.free_throw_rate_pctile,
            p.assist_pct_pctile,
            p.steal_pct_pctile,
            p.block_pct_pctile,
            md.*
        from stints st
        cross join team_threes tt
        cross join medians md
        left join stint_minutes m
               on m.player_id = st.player_id and m.team_id = st.team_id
        left join main_marts.mart_player_season s
               on s.season = st.season and s.player_id = st.player_id
        left join main_marts.mart_player_percentiles p
               on p.season = st.season and p.player_id = st.player_id
        left join main_marts.mart_player_defense d
               on d.season = st.season and d.player_id = st.player_id
        where st.games_played >= ?
        order by m.minutes desc nulls last, st.player_name, st.player_id
        """,
        (season, team, season, team, season, rotation_min_games(season)),
    )


def player_percentiles(season: str, player_id: int) -> pd.Series | None:
    """The player's mart_player_percentiles row for `season` (values,
    `<measure>_pctile` and is_qualified), or None when he has none."""
    df = q(
        """
        select *
        from main_marts.mart_player_percentiles
        where season = ? and player_id = ?
        """,
        (season, int(player_id)),
    )
    return None if df.empty else df.iloc[0]


# What league_player_rows takes from mart_player_defense, under the mart's
# names: the Defense section's stats (lib.defense_metrics.DEFENSE_METRICS)
# that mart_player_season doesn't already give per game.
SCATTER_DEFENSE_COLUMNS = (
    "d_fg_pct_diff",
    "rim_fg_pct",
    "deflections_per_36",
    "contested_per_36",
    "charges_per_36",
    "loose_balls_per_36",
    "box_outs_per_36",
    "fouls_per_36",
    "on_court_def_rating",
    "def_on_minus_off",
)

# What league_player_rows takes from mart_player_scoring: fouls drawn
# (2005-06 on), newer than some published warehouses.
SCATTER_SCORING_COLUMNS = ("fouls_drawn_per_36",)


def _guarded(alias: str, has: set[str], columns: tuple[str, ...]) -> list[str]:
    """`alias`.column for each of `columns` the mart has (`has`, its
    columns) and a null for the rest, so a published warehouse older than a
    column reads it as null instead of failing to bind."""
    return [f"{alias + '.' + col if col in has else 'null::double'} as {col}" for col in columns]


def league_player_rows(season: str, min_games: int) -> pd.DataFrame:
    """Every player in `season` with min_games+ games and each stat the
    player scatter offers, under mart_player_season's names, plus minutes
    (the season's total, for the Compare tab's floor), team (his
    last) and team_label (every team, "CHI → BOS"),
    SCATTER_DEFENSE_COLUMNS from mart_player_defense and
    SCATTER_SCORING_COLUMNS from mart_player_scoring.

    Those columns are null where the source doesn't cover the season
    (tracking from 2013-14, hustle from 2016-17, on/off at 500+ minutes,
    fouls drawn from 2005-06), and on a published warehouse older than the
    mart or a column of it, so the scatter can't hit a catalog or binder
    error there."""
    has = _columns("mart_player_defense")
    scoring_has = _columns("mart_player_scoring")
    defense = ",\n            ".join(
        _guarded("d", has, SCATTER_DEFENSE_COLUMNS)
        + _guarded("c", scoring_has, SCATTER_SCORING_COLUMNS)
    )
    join = (
        " left join main_marts.mart_player_defense d"
        " on d.season = s.season and d.player_id = s.player_id"
        if has
        else ""
    )
    if scoring_has:
        join += (
            " left join main_marts.mart_player_scoring c"
            " on c.season = s.season and c.player_id = s.player_id"
        )
    return q(
        f"""
        select
            s.player_id,
            s.player_name           as player,
            s.team,
            s.team_label,
            s.games_played,
            s.minutes,
            s.minutes_per_game,
            s.points_per_game,
            s.rebounds_per_game,
            s.assists_per_game,
            s.steals_per_game,
            s.blocks_per_game,
            s.threes_made_per_game,
            s.true_shooting_pct,
            s.effective_fg_pct,
            s.usage_pct,
            s.assist_pct,
            s.rebound_pct,
            s.turnover_pct,
            s.steal_pct,
            s.block_pct,
            s.three_point_attempt_rate,
            s.free_throw_rate,
            s.plus_minus_per_game   as plus_minus,
            s.player_impact_estimate,
            s.game_score,
            {defense}
        from main_marts.mart_player_season s{join}
        where s.season = ? and s.games_played >= ?
        order by s.player_id
        """,
        (season, int(min_games)),
    )


def top_scorers(season: str, limit: int) -> pd.DataFrame:
    """The `limit` qualified players in `season` with the most points per
    game, best first: player_id, season, player, team (his last), team_label
    and points_per_game. The Compare tab opens on the top two."""
    return q(
        """
        select
            player_id,
            season,
            player_name  as player,
            team_abbreviation as team,
            team_label,
            points_per_game
        from main_marts.mart_player_percentiles
        where season = ? and is_qualified
        order by points_per_game desc, player_id
        limit ?
        """,
        (season, int(limit)),
    )


def compare_seasons(player_id: int) -> list[str]:
    """The seasons the Compare tab can show for `player_id` (those the
    percentiles mart has a row for, qualified or not), newest first; empty
    for a player it doesn't hold."""
    df = q(
        """
        select season
        from main_marts.mart_player_percentiles
        where player_id = ?
        order by season desc
        """,
        (int(player_id),),
    )
    return df["season"].tolist()


def compare_line(season: str, player_id: int) -> pd.Series | None:
    """One player-season for the Compare tab, or None when the percentiles
    mart has no such row: who he was (player, team his last, team_label,
    games_played), whether he qualified, the per-game line and each radar
    measure's value with its `<measure>_pctile`.

    Percentiles are null for a player below the games cut and for a measure
    the era's box scores cannot give."""
    df = q(
        """
        select
            p.season,
            p.player_id,
            p.player_name             as player,
            p.team_abbreviation       as team,
            p.team_label,
            p.games_played,
            p.is_qualified,
            s.minutes_per_game,
            p.points_per_game,
            p.points_per_game_pctile,
            p.true_shooting_pct,
            p.true_shooting_pct_pctile,
            p.rebounds_per_game,
            p.rebound_pct,
            p.rebound_pct_pctile,
            p.assists_per_game,
            p.assist_pct,
            p.assist_pct_pctile,
            p.turnover_pct,
            p.turnover_pct_pctile,
            p.steals_per_game,
            p.steal_pct,
            p.steal_pct_pctile,
            p.blocks_per_game,
            p.block_pct,
            p.block_pct_pctile,
            p.threes_made_per_game,
            p.threes_made_per_game_pctile
        from main_marts.mart_player_percentiles p
        left join main_marts.mart_player_season s
               on s.season = p.season and s.player_id = p.player_id
        where p.season = ? and p.player_id = ?
        """,
        (season, int(player_id)),
    )
    return None if df.empty else df.iloc[0]
