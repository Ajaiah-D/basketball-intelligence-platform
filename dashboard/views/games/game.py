"""One game (/game?id=...): its final score, box score, then its charts. Pages
open it through nav.open_game, which also notes where its Back button goes."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from dashboard.lib import glossary, media, nav, tables, viz
from dashboard.lib import theme as T
from dashboard.lib.data import games as game_data
from dashboard.lib.data import seasons
from dashboard.lib.state import GAMES_FROM_KEY, SEASON_KEY
from dashboard.lib.tables import Col


def _made(made, att) -> str:
    return f"{int(made)}-{int(att)}"


def _foot_pct(made, att) -> str:
    pct = f"{made / att:.1%}" if att else "-"
    return f'{_made(made, att)}<div class="pct">{pct}</div>'


def box_score_html(rows: pd.DataFrame, team: str, side: str, pts: int, won: bool) -> str:
    """One team's box score card: logo, score, a row per player who played
    (most minutes first), team totals, and who didn't play."""
    played = rows[rows["min"].fillna(0) > 0].copy()
    dnp = rows.loc[rows["min"].fillna(0) <= 0, "player"].tolist()
    for col, m, a in (("fg", "fgm", "fga"), ("tp", "tpm", "tpa"), ("ft", "ftm", "fta")):
        played[col] = [_made(x, y) for x, y in zip(played[m], played[a], strict=True)]
    top = played["pts"].max() if len(played) else None
    cols = [
        Col("player", "Player", left=True, css=lambda v: "name"),
        Col("min", "MIN"),
        Col("pts", "PTS", css=lambda v: "hi" if v == top else ""),
        Col("reb", "REB"),
        Col("ast", "AST"),
        Col("stl", "STL"),
        Col("blk", "BLK"),
        Col("tov", "TO"),
        Col("fg", "FG", help="Field goals made-attempted."),
        Col("tp", "3P", help="Three-pointers made-attempted."),
        Col("ft", "FT", help="Free throws made-attempted."),
        Col("plus_minus", "+/-", fmt=tables.signed, help=glossary.TERMS["+/-"], css=tables.pos_neg),
    ]
    sums = played[
        ["min", "pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga", "tpm", "tpa", "ftm", "fta"]
    ].sum()
    # No minutes total: each player's minutes are rounded, so they rarely add
    # up to exactly 240 and a "241" would read as an error.
    foot = {k: f"{int(sums[k])}" for k in ("pts", "reb", "ast", "stl", "blk", "tov")}
    foot.update(
        player="Team",
        fg=_foot_pct(sums.fgm, sums.fga),
        tp=_foot_pct(sums.tpm, sums.tpa),
        ft=_foot_pct(sums.ftm, sums.fta),
    )
    color = T.team_color(team)
    team_id = rows["team_id"].iloc[0] if len(rows) else None
    logo = (
        media.team_logo_html(int(team_id), team, size=34, color=color)
        if team_id is not None
        else T.team_dot(team)
    )
    head = (
        f'<div class="bip-box-head">{logo}<span class="tm">{html.escape(team)}</span>'
        f'<span class="side">{side}</span>'
        f'<span class="sc{" winner" if won else ""}">{pts}</span></div>'
    )
    dnp_html = (
        f'<div class="bip-box-dnp">Did not play: {html.escape(", ".join(dnp))}</div>' if dnp else ""
    )
    return (
        f'<div class="bip-card" style="border-top:3px solid {color}">{head}'
        f"{tables.html_table(played, cols, foot=foot)}{dnp_html}</div>"
    )


OPEN_KEY = "games_open"  # (game id, the season box's value) of the open game


def top_line(rows: pd.DataFrame) -> str:
    """A team's top scorer: 'Cooper Flagg 35 pts, 7 reb, 11 ast'."""
    if rows.empty:
        return ""
    r = rows.sort_values("pts", ascending=False, kind="stable").iloc[0]
    line = f"{int(r.pts)} pts, {int(r.reb)} reb, {int(r.ast)} ast"
    return f"<b>{html.escape(r.player)}</b> {line}"


def score_html(g: Any, box: pd.DataFrame) -> str:
    """The final score, each side over its top scorer."""
    sides = []
    for team, pts, won in (
        (g.away, g.away_pts, g.away_pts > g.home_pts),
        (g.home, g.home_pts, g.home_pts > g.away_pts),
    ):
        sides.append(
            f'<div class="side{" winner" if won else ""}">'
            f'<div class="tm">{media.logo_icon(team, 34)}{html.escape(team)}</div>'
            f'<div class="sc">{int(pts)}</div>'
            f'<div class="top">{top_line(box[box.team == team])}</div></div>'
        )
    day = f"{g.game_date:%A, %B} {g.game_date.day}, {g.game_date.year}"
    return (
        f'<div class="bip-card bip-score"><div class="day">{day} · Final</div>'
        f'<div class="sides">{"".join(sides)}</div></div>'
    )


# The page sometimes keeps the scroll position of the list the game was clicked in,
# which would open it halfway down. The id makes it run once for each game.
_TO_TOP = """<script>/* {game_id} */
document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);</script>"""


def _match_season(season: str) -> None:
    """The Back button's callback: leave on the game's season (a shared link
    can open a game from another one)."""
    # Or the page would read the change as the reader moving the season box.
    st.session_state.pop(OPEN_KEY, None)
    if season in seasons.seasons():
        st.session_state[SEASON_KEY] = season


def _back(season: str, day: str | None) -> None:
    """The way back; for a shared link, the game's own day."""
    origin = st.session_state.get(GAMES_FROM_KEY) or {
        "label": "Games",
        "page": "games",
        "query": {"day": day} if day else {},
    }
    if st.button(
        f"Back to {origin['label']}",
        icon=":material/arrow_back:",
        key="games_back",
        on_click=_match_season,
        args=(season,),
    ):
        nav.go(origin["page"], **origin["query"])


def _game(g: Any) -> None:
    st.markdown(f"## {g.away} at {g.home} &nbsp;{T.chip(g.season)}", unsafe_allow_html=True)
    box = game_data.game_box_score(g.game_id)
    st.markdown(score_html(g, box), unsafe_allow_html=True)

    st.markdown("#### Box score")
    if box.empty:
        st.caption("No box score for this game.")
    else:
        home_won = g.home_pts > g.away_pts
        for team, side, pts, won in (
            (g.away, "Away", g.away_pts, not home_won),
            (g.home, "Home", g.home_pts, home_won),
        ):
            st.markdown(
                box_score_html(box[box.team == team], team, side, int(pts), won),
                unsafe_allow_html=True,
            )

    if g.game_id not in game_data.pbp_game_ids():
        return
    pbp = game_data.game_pbp(g.game_id)
    flow, shots = st.columns([3, 2])
    with flow:
        st.markdown("#### Game flow")
        st.caption("Score margin over time.")
        st.plotly_chart(
            viz.game_worm(pbp, g.home, g.away), config=viz.PLOTLY_CONFIG, width="stretch"
        )
    with shots:
        st.markdown("#### Shot chart")
        st.caption("Every attempt, colored by team.")
        st.plotly_chart(
            viz.shot_chart(pbp, g.home, g.away), config=viz.PLOTLY_CONFIG, width="stretch"
        )


def render() -> None:
    """The game in the web address. Moving the season box asks for that
    season's games instead."""
    season = st.session_state.get(SEASON_KEY) or seasons.latest_season()
    game_id = st.query_params.get(nav.GAME_PARAM, "")
    was_open = st.session_state.get(OPEN_KEY)
    if was_open and was_open[0] == game_id and was_open[1] != season:
        st.session_state.pop(OPEN_KEY)
        nav.go("games")
    g: Any = next(game_data.game(game_id).itertuples(), None)
    # Side by side, so the script's empty element adds no space to the page.
    with st.container(horizontal=True):
        if g is None:
            _back(season, None)
        else:
            _back(g.season, f"{g.game_date:%Y-%m-%d}")
            st.html(
                _TO_TOP.format(game_id=g.game_id),
                width="content",
                unsafe_allow_javascript=True,
            )
    if g is None:
        st.info("That game isn't in the data.")
        return
    st.session_state[OPEN_KEY] = (game_id, season)
    _game(g)
