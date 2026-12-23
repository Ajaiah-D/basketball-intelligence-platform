"""The Climb's page: the next opponent, three players to choose from, and what
the last choice did. One tap is a whole round (rules in lib/climb.py).

Session state: RUN, one dict per run: "teams" (the eight opponents), "rung",
"losses", "picks" (pool labels), "offer" (three pool labels), "last" (what the
last round did) and "log" (every series, for the share text). BEST is the
furthest rung this session.
"""

from __future__ import annotations

import html
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from dashboard.lib import climb, media
from dashboard.lib import theme as T
from dashboard.lib.data import arcade as arcade_data
from dashboard.views.arcade.team_builder.results import model_meta
from dashboard.views.arcade.team_builder.roster import last_team

# Session-state keys.
RUN = "climb_run"
BEST = "climb_best"


def _pool() -> pd.DataFrame:
    return climb.player_pool(arcade_data.player_impact_pool(None))


def _name(team: dict[str, Any]) -> str:
    return f"{team['season']} {team['team_name']}"


def _start() -> None:
    rng = np.random.default_rng()
    st.session_state[RUN] = {
        "teams": climb.pick_opponents(arcade_data.climb_teams(), rng),
        "rung": 0,
        "losses": 0,
        "picks": [],
        "offer": climb.offer(_pool(), set(), rng),
        "last": None,
        "log": [],
    }


def _over(run: dict[str, Any]) -> bool:
    return run["rung"] == climb.RUNGS or run["losses"] == climb.LOSSES_ALLOWED


def _take(label: int) -> None:
    """One round: he joins, the team plays, and the next three are dealt."""
    run = st.session_state.get(RUN)
    if run is None or _over(run) or label not in run["offer"]:
        return  # a double click: this round has already been played
    rng = np.random.default_rng()
    pool, meta = _pool(), model_meta()
    before = climb.team_rating(pool.loc[run["picks"]], meta)
    run["picks"].append(label)
    after = climb.team_rating(pool.loc[run["picks"]], meta)
    team = run["teams"][run["rung"]]
    series = climb.play_series(after, float(team["net_rating"]), rng)
    best = max(run["offer"], key=lambda k: float(pool["impact"].loc[k]))
    run["last"] = {
        "won": series.won,
        "score": f"{series.wins}-{series.losses}",
        "team": _name(team),
        "player": str(pool["player"].loc[label]),
        "before": before,
        "after": after,
        "best": None if best == label else str(pool["player"].loc[best]),
    }
    run["log"].append(series.won)
    if series.won:
        run["rung"] += 1
    else:
        run["losses"] += 1
    st.session_state[BEST] = max(st.session_state.get(BEST, 0), run["rung"])
    taken = {int(i) for i in pool["player_id"].loc[run["picks"]]}
    run["offer"] = [] if _over(run) else climb.offer(pool, taken, rng)


def _steps(run: dict[str, Any]) -> str:
    """The climb so far: a step per rung, and the losses left."""
    steps = "".join(
        f'<span class="{"done" if i < run["rung"] else "now" if i == run["rung"] else ""}"></span>'
        for i in range(climb.RUNGS)
    )
    left = climb.LOSSES_ALLOWED - run["losses"]
    lives = f"{left} {'life' if left == 1 else 'lives'} left" if left else "Out of lives"
    return (
        f'<div class="bip-climb"><b>{run["rung"]} of {climb.RUNGS} beaten</b>'
        f'<div class="bip-steps">{steps}</div><b>{lives}</b></div>'
    )


def _last(last: dict[str, Any]) -> None:
    text = (
        f"**{'Won' if last['won'] else 'Lost'} {last['score']}** against the {last['team']}. "
        f"{last['player']} took your team from {last['before']:+.1f} to {last['after']:+.1f}. "
        + (
            f"The best of the three was {last['best']}."
            if last["best"]
            else "Best pick of the three!"
        )
    )
    (st.success if last["won"] else st.error)(text)


def _opponent(team: dict[str, Any], rung: int, ours: float | None) -> str:
    """The team to beat, and the chance as things stand once there is a team."""
    odds = ""
    if ours is not None:
        chance = climb.series_odds(ours, float(team["net_rating"]))
        odds = f" As you are, you'd win the series <b>{chance:.0%}</b> of the time."
    boss = "The final boss" if rung == climb.RUNGS - 1 else f"Opponent {rung + 1} of {climb.RUNGS}"
    return (
        '<div class="bip-hero bip-foe"><div>'
        f'<div class="bip-hero-sub">{boss}</div>'
        f'<div class="bip-hero-title">{html.escape(_name(team))}</div>'
        f'<div class="bip-hero-sub">{int(team["wins"])}-{int(team["losses"])} that season.{odds}</div></div>'
        f"{media.team_logo_html(int(team['team_id']), str(team['team']), size=86)}</div>"
    )


def _card(r: Any) -> str:
    team = last_team(str(r.team))
    color = T.team_color(team)
    return (
        f'<div class="bip-card bip-pc bip-pick" style="border-top:3px solid {color}">'
        f'<div class="bip-pick-face">'
        f"{media.avatar_html(int(r.player_id), str(r.player), size=104, ring=color)}</div>"
        f'<div class="bip-pick-text"><div class="bip-pc-name">{html.escape(str(r.player))}</div>'
        f'<div class="bip-pc-meta"><span>{r.season}</span><span>{T.team_dot(team)}{team}</span></div>'
        f'<div class="bip-pc-meta"><span><b>{r.ppg:.1f}</b> pts</span><span><b>{r.rpg:.1f}</b> reb'
        f"</span><span><b>{r.apg:.1f}</b> ast</span></div>"
        f"{media.credit_html(int(r.player_id))}</div></div>"
    )


def _your_team(rows: pd.DataFrame) -> str:
    """The team so far as a row of faces, best first."""
    faces = "".join(
        f'<span class="bip-mate">{media.avatar_html(int(r.player_id), str(r.player), size=44, ring=T.team_color(last_team(str(r.team))))}'  # type: ignore[arg-type]  # stubs type an itertuples field as any scalar
        f"<small>{html.escape(str(r.player).split(' ', 1)[-1])}</small></span>"
        for r in rows.sort_values("impact", ascending=False).itertuples()
    )
    return f'<div class="bip-mates">{faces}</div>'


def _share(run: dict[str, Any]) -> str:
    marks = "".join("W" if won else "L" for won in run["log"])
    ended = "Cleared The Climb" if run["rung"] == climb.RUNGS else "The Climb"
    return f"{ended}: beat {run['rung']} of {climb.RUNGS} ({marks})\nbasketball-intelligence-platform.streamlit.app/arcade"


def _finish(run: dict[str, Any], rows: pd.DataFrame) -> None:
    if run["rung"] == climb.RUNGS:
        st.markdown("### You beat them all")
        st.balloons()
    else:
        st.markdown(f"### The {_name(run['teams'][run['rung']])} ended your climb")
    st.button("Climb again", key="climb_again", type="primary", on_click=_start)
    st.markdown("#### Your team")
    st.markdown(_your_team(rows), unsafe_allow_html=True)
    st.caption("Copy your result:")
    st.code(_share(run), language=None)


def render_climb() -> None:
    if not arcade_data.player_impact_available():
        st.info("The Climb needs a newer copy of the data. Check back after the next refresh.")
        return
    if RUN not in st.session_state:
        _start()
    run = st.session_state[RUN]
    pool = _pool()
    if any(k not in pool.index for k in [*run["picks"], *run["offer"]]):
        _start()  # the data was refreshed mid-run and the pool is shorter
        run = st.session_state[RUN]
    rows = pool.loc[run["picks"]]
    st.markdown(_steps(run), unsafe_allow_html=True)
    if run["last"]:
        _last(run["last"])
    if _over(run):
        _finish(run, rows)
        return
    ours = climb.team_rating(rows, model_meta()) if len(rows) else None
    st.markdown(_opponent(run["teams"][run["rung"]], run["rung"], ours), unsafe_allow_html=True)
    st.markdown("#### Pick one, then watch them play")
    for k, (col, label) in enumerate(zip(st.columns(climb.OFFERS), run["offer"], strict=False)):
        r = pool.loc[label]
        with col:
            st.markdown(_card(r), unsafe_allow_html=True)
            st.button(
                f"Take {r.player}",
                key=f"climb_take_{k}",
                type="primary",
                width="stretch",
                on_click=_take,
                args=(label,),
            )
    if len(rows):
        st.markdown("#### Your team")
        st.markdown(_your_team(rows), unsafe_allow_html=True)
