"""The numbers behind the Teams page's Scouting tab: mart_team_style,
mart_player_skill and each player's games. The three marts are newer than
some published warehouses, so the tab checks scouting_available() first."""

from __future__ import annotations

import pandas as pd

from .core import objects_exist, q

SCOUTING_MARTS = (
    "main_marts.mart_team_style",
    "main_marts.mart_player_skill",
    "main_marts.mart_team_profile",
)


def scouting_available() -> bool:
    """Whether the warehouse has all three scouting marts."""
    return objects_exist(*SCOUTING_MARTS)


def team_style(season: str) -> pd.DataFrame:
    return q("select * from main_marts.mart_team_style where season = ?", (season,))


def player_skill(season: str) -> pd.DataFrame:
    return q("select * from main_marts.mart_player_skill where season = ?", (season,))


def player_games(season: str) -> pd.DataFrame:
    return q(
        """
        select game_id, game_date, player_id, player_name, team_id, minutes_played
        from main_marts.mart_player_game
        where season = ?
        """,
        (season,),
    )


def team_pace(season: str, team_id: int) -> tuple[float, int] | None:
    """(pace, league rank) from mart_team_profile, or None."""
    df = q(
        "select pace, pace_rank from main_marts.mart_team_profile where season = ? and team_id = ?",
        (season, team_id),
    )
    if df.empty or pd.isna(df["pace"].iloc[0]) or pd.isna(df["pace_rank"].iloc[0]):
        return None
    return float(df["pace"].iloc[0]), int(df["pace_rank"].iloc[0])


def team_games_played(season: str, team_id: int) -> int:
    df = q(
        """
        select count(distinct game_id) as n
        from main_marts.mart_player_game
        where season = ? and team_id = ?
        """,
        (season, team_id),
    )
    return int(df["n"].iloc[0]) if len(df) else 0
