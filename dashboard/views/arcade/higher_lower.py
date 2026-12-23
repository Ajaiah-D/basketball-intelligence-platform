"""Higher or Lower: two player-seasons from any era, guess who averaged more.

One tap is a round: the answer to the last pair shows above the next pair.

Session state: ROUND (both rows and the stat), LAST (whether the last guess
was right, and its answer), STREAK and BEST (the run of correct guesses and
the best run this session); the pick buttons are PICK_A and PICK_B.
"""

import random

import pandas as pd
import streamlit as st

from dashboard.lib import theme as T
from dashboard.lib.data import arcade as arcade_data
from dashboard.views.arcade.cards import player_card

# Session-state keys.
ROUND = "hl"
LAST = "hl_last"
STREAK = "hl_streak"
BEST = "hl_best"
PICK_A = "hl_a"
PICK_B = "hl_b"

STATS = {
    "ppg": ("points", "PPG"),
    "rpg": ("rebounds", "RPG"),
    "apg": ("assists", "APG"),
    "tpg": ("threes made", "3PM/game"),
}


def hl_new_round() -> None:
    pool = arcade_data.arcade_pool()
    stat = random.choice(list(STATS))
    # pick two seasons with meaningfully different values so rounds are fair
    for _ in range(50):
        pair = pool.sample(2)
        a, b = pair.iloc[0], pair.iloc[1]
        if abs(a[stat] - b[stat]) >= 0.6 and a["player_id"] != b["player_id"]:
            break
    st.session_state[ROUND] = {"a": a, "b": b, "stat": stat}


def hl_pick(side: str) -> None:
    g = st.session_state[ROUND]
    a, b, stat = g["a"], g["b"], g["stat"]
    picked, other = (a, b) if side == "a" else (b, a)
    correct = bool(picked[stat] >= other[stat])
    high, low = (a, b) if a[stat] >= b[stat] else (b, a)
    st.session_state[LAST] = {
        "correct": correct,
        "answer": (
            f"{high['player']} **{high[stat]:.1f}**, {low['player']} **{low[stat]:.1f}** "
            f"{STATS[stat][1]}"
        ),
    }
    st.session_state[STREAK] = st.session_state.get(STREAK, 0) + 1 if correct else 0
    st.session_state[BEST] = max(st.session_state.get(BEST, 0), st.session_state[STREAK])
    hl_new_round()


def render_higher_lower() -> None:
    if ROUND not in st.session_state:
        hl_new_round()
    g = st.session_state[ROUND]
    a, b = g["a"], g["b"]
    noun, label = STATS[g["stat"]]

    s1, s2, _ = st.columns([1, 1, 3])
    s1.markdown(T.kpi("Streak", str(st.session_state.get(STREAK, 0))), unsafe_allow_html=True)
    s2.markdown(T.kpi("Best", str(st.session_state.get(BEST, 0))), unsafe_allow_html=True)
    last = st.session_state.get(LAST)
    if last:
        if last["correct"]:
            st.success(f"Right! {last['answer']}")
        else:
            st.error(f"Not this time. {last['answer']}")

    st.markdown(f"#### Who averaged more **{noun}** ({label})?")
    for col, row, key, side in zip(st.columns(2), (a, b), (PICK_A, PICK_B), "ab", strict=True):
        with col:
            st.markdown(player_card(row), unsafe_allow_html=True)
            st.button(
                f"Pick {row.player}",
                key=key,
                type="primary",
                width="stretch",
                on_click=hl_pick,
                args=(side,),
            )
    if pd.notna(a.get("age")) or pd.notna(b.get("age")):
        st.caption("Ages are the NBA's, as of the end of that season.")
