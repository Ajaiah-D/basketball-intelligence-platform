"""Arcade - games built on 47 seasons of real NBA data.

  higher_lower.py   Higher or Lower: guess who averaged more
  mystery.py        Mystery Player: identify a season from clues
  five.py           Starting Five: five picks, then one season
  team_builder/     the full team builder, behind a switch under Starting Five:
                    Build and Draft modes, then simulated seasons
  cards.py          the player-season card the first two games share

Each game keeps its session state under its own prefix (five*, hl*, my*, tb_*);
the keys are documented in its module. This module is the page: a title and
one tab per game.
"""

import streamlit as st

from dashboard.lib.data import seasons
from dashboard.lib.tabs import keyed_tabs
from dashboard.views.arcade.five import render_five
from dashboard.views.arcade.higher_lower import render_higher_lower
from dashboard.views.arcade.mystery import render_mystery
from dashboard.views.arcade.team_builder import render_build_team

FIVE, HIGHER, MYSTERY = "Starting Five", "Higher or Lower", "Mystery Player"
TABS = [FIVE, HIGHER, MYSTERY]
TAB_KEY = "arcade_tab"
BUILDER = "tb_open"


def render() -> None:
    n = len(seasons.seasons())
    st.markdown(
        f'## Arcade &nbsp;<span class="bip-chip">{n} seasons of data</span>',
        unsafe_allow_html=True,
    )
    # Only the open game runs, so a tap in one doesn't redraw the others.
    active, tabs = keyed_tabs(TABS, TAB_KEY)
    with tabs[active]:
        if active == HIGHER:
            render_higher_lower()
        elif active == MYSTERY:
            render_mystery()
        else:
            render_five()
            st.divider()
            if st.toggle(
                "Build a whole eight-man team yourself",
                key=BUILDER,
                help="The full builder: search every player-season, spend a budget and "
                "simulate a season.",
            ):
                render_build_team()
