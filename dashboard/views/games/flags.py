"""Scouting flags under a day's upcoming games: the plays that line up in
each, on observed numbers."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from core.constants import SCOUTING_FIRST_SEASON
from dashboard.lib import scouting as sc
from dashboard.lib import tables
from dashboard.lib import theme as T
from dashboard.lib.data import scouting as scouting_data
from dashboard.lib.tables import Col

FLAGS_HEAD = "Scouting flags"
FLAGS_NONE = "No game on this day has a play that lines up on these numbers."
FLAGS_CAPTION = (
    f"Flagged when a team runs a play {sc.COLLISION_MIN_POSS_PG:g}+ times a game at or above "
    f"league points per possession, and the other team allows at least "
    f"{sc.COLLISION_LEAK_MIN:g} above league on it. Season-to-date numbers; doesn't know who "
    "is injured or resting. More on each team in Teams, then Scouting."
)


def _team_cell(abbr: str, rest: str = "") -> str:
    return f"{T.team_dot(abbr)}<b>{html.escape(abbr)}</b>{rest}"


def _lg(v: float) -> str:
    return f'<span class="bip-flag-lg">league {v:.2f}</span>'


def flag_table(flags: pd.DataFrame, games: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """(one row per flag, in the day's game order, the game named on its
    first row only; the matchups of the games with no flag). The cells are
    ready-made HTML for tables.html_table."""
    rows: list[dict[str, Any]] = []
    quiet: list[str] = []
    g: Any
    for g in games.itertuples():
        label = f"{g.away} @ {g.home}"
        mine = flags[flags["game_id"] == g.game_id]
        if mine.empty:
            quiet.append(label)
            continue
        r: Any
        for i, r in enumerate(mine.itertuples()):
            gap = r.our_allowed - r.league_def_ppp
            rows.append(
                {
                    "first": i == 0,
                    "game": f'<span class="bip-flag-game">{html.escape(label)}</span>'
                    if i == 0
                    else "",
                    "play": _team_cell(
                        str(r.attacker), f" {html.escape(sc.SKILL_NAMES.get(r.skill, r.skill))}"
                    ),
                    "runs": f"{r.their_poss_pg:.1f}",
                    "scores": f"{r.their_ppp:.2f}{_lg(r.league_off_ppp)}",
                    "allowed": _team_cell(str(r.defender), f" {r.our_allowed:.2f}")
                    + f'<span class="bip-flag-gap">{gap:+.2f}</span>',
                }
            )
    return pd.DataFrame(rows, columns=["first", "game", "play", "runs", "scores", "allowed"]), quiet


FLAG_COLS = [
    Col("game", "Game", fmt=str, left=True),
    Col("play", "Play", fmt=str, left=True, help="The team on offense and the play it runs."),
    Col("runs", "A game", fmt=str, help="How many times a game they run it this season."),
    Col(
        "scores",
        "They score",
        fmt=str,
        help="Their points per possession on it, next to the league's.",
    ),
    Col(
        "allowed",
        "Defense allows",
        fmt=str,
        left=True,
        help="Points per possession the other team allows on it, and how far above the league's.",
    ),
]


def _flag_row_css(r: Any) -> str:
    # A line above each game's first flag.
    return "bip-flag-first" if r.first else ""


def scouting_flags(games: pd.DataFrame, season: str) -> None:
    """The plays that line up in each of the day's games still to come."""
    if season < SCOUTING_FIRST_SEASON or not scouting_data.scouting_available():
        return
    style = scouting_data.team_style(season)
    if style.empty:
        return
    rows, quiet = flag_table(sc.slate_flags(style, games), games)
    st.markdown(f'<div class="bip-sched-head">{FLAGS_HEAD}</div>', unsafe_allow_html=True)
    if rows.empty:
        st.markdown(FLAGS_NONE)
    else:
        table = tables.html_table(rows, FLAG_COLS, row_css=_flag_row_css)
        st.markdown(
            table.replace('class="bip-table"', 'class="bip-table bip-flags"', 1),
            unsafe_allow_html=True,
        )
        if quiet:
            st.caption("No flags: " + ", ".join(quiet))
    st.caption(FLAGS_CAPTION)
