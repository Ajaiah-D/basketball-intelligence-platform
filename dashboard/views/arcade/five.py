"""Starting Five's page: three players for each spot, then the season (rules in
lib/five.py).

Session state: GAME, one dict per game: "picks" and "offers" (row labels, one
list of three per spot) and "typical" and "wins" once the fifth pick has played the season.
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

SHAPE_NAMES = {
    "rebounding": "Rebounding",
    "rim_protection": "Rim protection",
    "passing": "Passing",
    "threes": "Three-point shooting",
}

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


def _model() -> five.Model:
    """An average team is the average of the real rotations, which are better
    than whole rosters: an eight-man team has no end of the bench."""
    average = float(arcade_data.lineup_teams()["value"].mean()) / sim.STARTERS
    return five.Model(float(arcade_data.player_impact_meta()["value_scale"]), average)


def _take(label: int) -> None:
    game = st.session_state.get(GAME)
    if game is None or game["wins"] is not None or label not in game["offers"][-1]:
        return  # a double click: this spot is already filled
    players = arcade_data.five_players()
    game["picks"].append(label)
    if len(game["picks"]) < len(five.SPOTS):
        _deal(game, players)
        return
    game["typical"] = five.record(players["value"].loc[game["picks"]].tolist(), _model())
    game["wins"] = five.with_luck(game["typical"], np.random.default_rng())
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
    if wins < five.GOAL_WINS:
        return f"{same} the {name}. {_wins(five.GOAL_WINS - wins)} short of a 60-win team."
    return f"{same} the {name}. A 60-win team! The best ever went 73-9."


def _wins(n: int) -> str:
    return f"{n} win" if n == 1 else f"{n} wins"


def _worth(wins: int) -> str:
    """What a pick does for an average team, in words."""
    if wins < 0:
        return f"costs an average team {_wins(-wins)}"
    return (
        f"adds {_wins(wins)} to an average team" if wins else "changes nothing on an average team"
    )


def _luck(wins: int, typical: int) -> str:
    """Which part of the record was luck."""
    if wins == typical:
        return f"A {typical}-win team, with no luck either way."
    kind = "good" if wins > typical else "bad"
    return f"A {typical}-win team, with {_wins(abs(wins - typical))} of {kind} luck."


def _result(game: dict[str, Any], players: pd.DataFrame) -> None:
    wins = game["wins"]
    team = five.closest_team(arcade_data.finished_teams(), wins)
    st.markdown(
        '<div class="bip-hero bip-foe"><div><div class="bip-hero-sub">Your team finished</div>'
        f'<div class="bip-five-record">{wins}-{sim.SEASON_GAMES - wins}</div>'
        f'<div class="bip-hero-sub"><b>{_luck(wins, game["typical"])}</b></div>'
        f'<div class="bip-hero-sub">{html.escape(_verdict(wins, team))}</div></div>'
        f"{media.team_logo_html(int(team['team_id']), str(team['team']), size=86)}</div>",
        unsafe_allow_html=True,
    )
    if wins > five.RECORD_WINS:
        st.balloons()
    again, best = st.columns([1, 3], vertical_alignment="center")
    again.button("Play again", key="five_again", type="primary", width="stretch", on_click=_start)
    best.caption(f"Your best this visit: {st.session_state.get(BEST, wins)} wins")
    teams = arcade_data.lineup_teams()
    model = _model()
    picked = players.loc[game["picks"]]

    st.markdown("#### What each pick was worth")
    st.markdown(_lineup(players, game["picks"]), unsafe_allow_html=True)
    lines = []
    for pick in five.review(players, game["picks"], game["offers"], model):
        line = f"- **{pick.player}** {_worth(pick.wins)}."
        if pick.better:
            line += f" {pick.better} was worth {_wins(pick.better_by)} more."
        lines.append(line)
    st.markdown("\n".join(lines))

    st.markdown("#### What kind of team it is")
    shape = {skill: five.on_floor(picked[skill].tolist(), 0.0) for skill in five.SHAPE}
    st.markdown(
        "\n".join(
            f"- **{name}:** more than {five.ahead_of(teams, skill, shape[skill])}% of real teams"
            for skill, name in SHAPE_NAMES.items()
        )
    )
    st.markdown("**The real teams most like yours**")
    value = five.on_floor(picked["value"].tolist(), model.average)
    st.markdown(
        "\n".join(
            f"- {t.season} {t.team_name}: {t.wins}-{t.losses}"
            for t in five.similar_teams(teams, value, shape, model).itertuples()
        )
    )
    with st.expander("Where the record comes from"):
        st.markdown(
            "**Player value.** How much better a player made his team that season: his box score, "
            "adjusted for how the team really did with him on the court, which is where defense "
            "shows up. Before 1996-97 only the box score exists.\n\n"
            "**The record.** The five values are added up by minutes, with an average bench, and "
            "turned into the wins such a team would typically get in an 82-game season, "
            "going by how real teams' ratings turned into wins. A season then swings by up to 3 wins of luck, "
            "and the top of the page says how many.\n\n"
            "**Why style doesn't change it.** We rated players on their past seasons and predicted "
            "how good 776 real teams would be. Rebounding, rim protection, passing, shooting, "
            "height and several stars sharing the ball barely changed the predictions once the "
            "players' value was counted."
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
        st.markdown(
            "Pick a starting five, then see how many games they'd win. Can you build a 60-win team?"
        )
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
