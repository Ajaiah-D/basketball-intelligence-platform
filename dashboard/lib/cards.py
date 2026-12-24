"""HTML cards shared by more than one page. A view must not import another
view, so a card that two pages draw lives here."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from . import matchup, media, nav, tables


def _side(team: str, value: str, cls: str) -> str:
    return (
        f'<div class="bip-game-line"><span class="tm{cls}">'
        f"{media.logo_icon(team, 20)}{html.escape(team)}</span>"
        + (f'<span class="sc{cls}">{value}</span>' if value else "")
        + "</div>"
    )


def _card(kind: str, head: str, lines: str, foot: str) -> str:
    return (
        f'<div class="bip-game{kind}"><div class="bip-game-date">{html.escape(head)}</div>{lines}'
        + (f'<div class="bip-game-foot">{foot}</div>' if foot else "")
        + "</div>"
    )


def game_card(r: Any) -> str:
    """One finished game: a small line above, away and home with the winner in
    bold, and a line below. `r` is an itertuples row with away, home,
    away_pts, home_pts and game_date, and optionally head (instead of the
    date) and foot."""
    lines = "".join(
        _side(team, str(int(pts)), " winner" if pts > other else "")
        for team, pts, other in (
            (r.away, r.away_pts, r.home_pts),
            (r.home, r.home_pts, r.away_pts),
        )
    )
    head = getattr(r, "head", None) or f"{r.game_date:%a, %b} {r.game_date.day}"
    return _card("", head, lines, html.escape(getattr(r, "foot", "")))


def upcoming_card(r: Any) -> str:
    """One game to come, with the model's chance for each side where a finished
    game has its score, and the pick named below. `r` has away, home, head
    and win_probability (the home team's)."""
    found = matchup.pick(r.away, r.home, r.win_probability)
    if found is None:
        return _card(" next", r.head, _side(r.away, "", "") + _side(r.home, "", ""), "")
    team, _ = found
    home_fav, pct = matchup.favourite_pct(r.win_probability)
    home_pct = pct if home_fav else 100 - pct
    lines = "".join(
        _side(side, f"{chance}%", " pick" if side == team else "")
        for side, chance in ((r.away, 100 - home_pct), (r.home, home_pct))
    )
    foot = f'<span class="pick">Model pick: {html.escape(team)}</span>' if team else "Toss-up"
    return _card(" next", r.head, lines, foot)


def game_grid(games: pd.DataFrame, key: str, label: str, page: str, **query: str) -> None:
    """The games as cards, in reading order; a finished one is a button that
    opens it. `label`, `page` and `query` are the way back (nav.open_game).
    An invisible button covers the card (theme.py), since a card's HTML can't
    be one itself. `key` tells two grids on a page apart."""
    r: Any
    with st.container(key=f"game_grid_{key}"):
        for r in games.itertuples():
            if tables.is_missing(r.home_pts):
                st.markdown(upcoming_card(r), unsafe_allow_html=True)
                continue
            with st.container(key=f"gamecard_{r.game_id}"):
                st.markdown(game_card(r), unsafe_allow_html=True)
                if st.button(
                    f"Open {r.away} at {r.home}, {r.game_date:%b} {r.game_date.day}",
                    key=f"open_game_{r.game_id}",
                ):
                    nav.open_game(r.game_id, label, page, **query)
