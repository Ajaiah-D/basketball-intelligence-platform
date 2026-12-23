"""Starting Five's page: three players for each spot, then the season (rules in
lib/five.py).

Session state: GAME, one dict per game: "picks" and "offers" (row labels, one
list of three per spot) and "wins" once the fifth pick has played the season.
BEST is the most wins this session.
"""

from __future__ import annotations

import html
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from dashboard.lib import five, media, sim
from dashboard.lib import theme as T
from dashboard.lib.data import arcade as arcade_data
from dashboard.views.arcade.team_builder.roster import last_team

# Session-state keys.
GAME = "five_game"
BEST = "five_best"


def _deal(game: dict[str, Any], players: pd.DataFrame) -> None:
    """Three players for the next empty spot."""
    letter = five.SPOTS[len(game["picks"])][0]
    taken = {int(i) for i in players["player_id"].loc[game["picks"]]}
    pool = five.position_pools(players)[letter]
    game["offers"].append(five.offer(pool, taken, np.random.default_rng()))


def _start() -> None:
    game: dict[str, Any] = {"picks": [], "offers": [], "wins": None}
    _deal(game, arcade_data.five_players())
    st.session_state[GAME] = game


def _take(label: int) -> None:
    game = st.session_state.get(GAME)
    if game is None or game["wins"] is not None or label not in game["offers"][-1]:
        return  # a double click: this spot is already filled
    players = arcade_data.five_players()
    game["picks"].append(label)
    if len(game["picks"]) < len(five.SPOTS):
        _deal(game, players)
        return
    parts = five.profile(five.values(players, game["picks"]))
    model = five.lineup_model(arcade_data.lineup_teams())
    season = sim.simulate_season_once(
        five.rating(parts, model), arcade_data.league_ratings(), np.random.default_rng()
    )
    game["wins"] = int(season["wins"])
    st.session_state[BEST] = max(st.session_state.get(BEST, 0), game["wins"])


def _lineup(players: pd.DataFrame, picks: list[int]) -> str:
    """The five spots in a row: faces for the filled ones."""
    out = []
    for spot, (_, name) in enumerate(five.SPOTS):
        if spot < len(picks):
            r = players.loc[[picks[spot]]].iloc[0]
            color = T.team_color(last_team(str(r["team"])))
            face = media.avatar_html(int(r["player_id"]), str(r["player"]), size=56, ring=color)
            text = html.escape(str(r["player"]).split(" ", 1)[-1])
        else:
            now = " now" if spot == len(picks) else ""
            face, text = f'<span class="bip-empty{now}"></span>', name
        out.append(f'<span class="bip-mate">{face}<small>{text}</small></span>')
    return f'<div class="bip-mates">{"".join(out)}</div>'


def _card(r: Any) -> str:
    team = last_team(str(r.team))
    color = T.team_color(team)
    return (
        f'<div class="bip-card bip-pc bip-pick" style="border-top:3px solid {color}">'
        f'<div class="bip-pick-face">'
        f"{media.avatar_html(int(r.player_id), str(r.player), size=128, ring=color)}</div>"
        f'<div class="bip-pick-text"><div class="bip-pc-name">{html.escape(str(r.player))}</div>'
        f'<div class="bip-pc-meta"><span>{r.season}</span><span>{T.team_dot(team)}{team}</span></div>'
        f'<div class="bip-pc-meta"><span><b>{r.ppg:.1f}</b> pts</span><span><b>{r.rpg:.1f}</b> reb'
        f"</span><span><b>{r.apg:.1f}</b> ast</span></div>"
        # A blank line holds the credit's place, so the three buttons line up.
        f"{media.credit_html(int(r.player_id)) or '<span class="bip-credit">&nbsp;</span>'}"
        "</div></div>"
    )


def _verdict(wins: int, team: pd.Series) -> str:
    """How the season compares with real ones."""
    name = f"{team['season']} {team['team_name']}"
    if wins > five.RECORD_WINS:
        return "The best season in NBA history. The record was 73-9, by the 2015-16 Warriors."
    same = "Same record as" if int(team["wins"]) == wins else "Closest real team:"
    return f"{same} the {name}. {five.RECORD_WINS + 1 - wins} more wins would break the record."


def _wins(n: int) -> str:
    return f"{n} win" if n == 1 else f"{n} wins"


def _worth(wins: int) -> str:
    """What a pick does for an average team, in words."""
    if wins < 0:
        return f"costs an average team {_wins(-wins)}"
    return (
        f"adds {_wins(wins)} to an average team" if wins else "changes nothing on an average team"
    )


def _result(game: dict[str, Any], players: pd.DataFrame) -> None:
    wins = game["wins"]
    team = five.closest_team(arcade_data.finished_teams(), wins)
    st.markdown(
        '<div class="bip-hero bip-foe"><div><div class="bip-hero-sub">Your team finished</div>'
        f'<div class="bip-five-record">{wins}-{sim.SEASON_GAMES - wins}</div>'
        f'<div class="bip-hero-sub">{html.escape(_verdict(wins, team))}</div></div>'
        f"{media.team_logo_html(int(team['team_id']), str(team['team']), size=86)}</div>",
        unsafe_allow_html=True,
    )
    if wins > five.RECORD_WINS:
        st.balloons()
    again, best = st.columns([1, 3], vertical_alignment="center")
    again.button("Play again", key="five_again", type="primary", width="stretch", on_click=_start)
    best.caption(f"Your best this visit: {st.session_state.get(BEST, wins)} wins")
    league = arcade_data.league_ratings()
    teams = arcade_data.lineup_teams()
    model = five.lineup_model(teams)
    parts = five.profile(five.values(players, game["picks"]))
    usual = round(five.expected_wins(five.rating(parts, model), league))

    st.markdown("#### What each pick was worth")
    st.markdown(_lineup(players, game["picks"]), unsafe_allow_html=True)
    lines = []
    for pick in five.review(players, game["picks"], game["offers"], league, model):
        line = f"- **{pick.player}** {_worth(pick.wins)}."
        if pick.better:
            line += f" {pick.better} was worth {_wins(pick.better_by)} more."
        lines.append(line)
    st.markdown("\n".join(lines))

    st.markdown("#### How they fit together")
    talent, ball, boards = five.part_wins(parts, model, league)
    st.markdown(
        "Wins gained or lost next to the average NBA team:\n"
        f"- **Talent:** {talent:+d}\n"
        f"- **Rebounding:** {boards:+d}\n"
        f"- **Sharing the ball:** {ball:+d}"
        + (" (too many players who need the ball)" if ball < 0 else "")
    )
    st.markdown("**The real teams built most like yours**")
    st.markdown(
        "\n".join(
            f"- {t.season} {t.team_name}: {t.wins}-{t.losses}"
            for t in five.similar_teams(teams, parts, model).itertuples()
        )
    )
    with st.expander("Where the record comes from"):
        st.markdown(
            f"Each player's value is how his team did with him on the court that season. How "
            f"five players add up is learned from {len(teams)} real teams since 1996-97: talent "
            "matters most, then rebounding, then not having too many players who need the ball. "
            "Extra shooters, a lead passer or a shot blocker were tested too, and added almost "
            "nothing beyond the players' own value.\n\n"
            f"Your bench is average. This five wins about {usual} games in a typical season; "
            "the record above is one season of 82 games against last season's teams, with the "
            "luck that comes with it."
        )


def render_five() -> None:
    if not arcade_data.five_available():
        st.info("Starting Five needs a newer copy of the data. Check back after the next refresh.")
        return
    players = arcade_data.five_players()
    game = st.session_state.get(GAME)
    if game is None or any(k not in players.index for k in [*game["picks"], *game["offers"][-1]]):
        _start()  # a first visit, or the data was refreshed mid-game
        game = st.session_state[GAME]
    if game["wins"] is not None:
        _result(game, players)
        return
    spot = len(game["picks"])
    if spot == 0:
        st.markdown("Pick a starting five, then see how many games they'd win. Can you beat 73-9?")
    st.markdown(_lineup(players, game["picks"]), unsafe_allow_html=True)
    st.markdown(f"#### Pick your {five.SPOTS[spot][1].lower()}")
    for k, (col, label) in enumerate(
        zip(st.columns(five.OFFERS), game["offers"][-1], strict=False)
    ):
        r = players.loc[label]
        with col:
            st.markdown(_card(r), unsafe_allow_html=True)
            st.button(
                f"Pick {r.player}",
                key=f"five_take_{k}",
                type="primary",
                width="stretch",
                on_click=_take,
                args=(label,),
            )
