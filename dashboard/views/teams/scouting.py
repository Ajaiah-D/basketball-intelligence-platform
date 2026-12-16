"""The Teams page's Scouting tab: one team's identity, strengths and the
Beware list (its weaknesses and who can likely punish them), with upcoming
games against Real threats flagged. Logic lives in lib/scouting.py; this
module only lays it out."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from core.constants import SCOUTING_FIRST_SEASON
from core.fmt import ordinal
from dashboard.lib import glossary
from dashboard.lib import scouting as sc
from dashboard.lib.data import schedule as schedule_data
from dashboard.lib.data import scouting as data
from dashboard.lib.widget_state import choice
from dashboard.views.teams.common import ROW_HEIGHT, TEAM_PICK_KEY, section

UPCOMING_DAYS = 14
CAVEAT = (
    "Every flag is a likelihood from season numbers, not a prediction. "
    "Doesn't know who is injured or resting."
)


def _pick_team(standings: pd.DataFrame) -> pd.Series:
    names = standings["team_name"].tolist()
    choice(TEAM_PICK_KEY, names)
    pick = st.selectbox("Team", names, label_visibility="collapsed", key=TEAM_PICK_KEY)
    return standings[standings["team_name"] == pick].iloc[0]


def _name(skill: str) -> str:
    return sc.SKILL_NAMES.get(skill, skill)


def _identity(
    season: str,
    style: pd.DataFrame,
    skills: pd.DataFrame,
    rot: pd.DataFrame,
    team_id: int,
    n_teams: int,
) -> None:
    section("Identity", "How this team plays, against the league average.")
    pace = data.team_pace(season, team_id)
    if pace is not None:
        st.markdown(
            f"Pace {pace[0]:.1f} possessions per 48 minutes ({pace[1]} of {n_teams}, 1 = fastest)."
        )
    off = style[(style["side"] == "offense") & (style["skill_group"].isin(["play_type", "zone"]))]
    league = off.groupby("skill")["frequency"].mean().rename("league")
    mine = off[off["team_id"] == team_id].set_index("skill")
    who = sc.carriers(skills, rot, team_id)
    table = pd.DataFrame(
        {
            "What": [_name(s) for s in mine.index],
            "Group": [
                "Play type" if g == "play_type" else "Shot zone" for g in mine["skill_group"]
            ],
            "Share %": mine["frequency"].round(1).values,
            "League %": league.reindex(mine.index).round(1).values,
            "Rank by use": mine["frequency_pctile"].values,
            "Who carries it": [", ".join(who.get(s, [])) for s in mine.index],
        }
    ).sort_values("Share %", ascending=False)
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        row_height=ROW_HEIGHT,
        column_config={
            "Rank by use": st.column_config.NumberColumn(
                "Use percentile", help="100 = uses it the most in the league", format="%.0f"
            )
        },
    )


def _strengths(style: pd.DataFrame, team_id: int) -> None:
    section("Strengths", "The team's best skills by league percentile.")
    cols = st.columns(2)
    for col, side, title in (
        (cols[0], "offense", "On offense"),
        (cols[1], "defense", "On defense"),
    ):
        top = sc.strengths(style, team_id, side)
        col.markdown(f"**{title}**")
        r: Any  # itertuples() rows: pandas-stubs types each field as any scalar
        for r in top.itertuples():
            col.markdown(f"- {_name(r.skill)}: {ordinal(round(r.efficiency_pctile))} percentile")


def _upcoming_threats(
    season: str, team: str, threat_teams: set[str], today: date | None = None
) -> list[str]:
    """Unplayed games from today through UPCOMING_DAYS ahead against a threat team."""
    games = schedule_data.team_schedule(season, team)
    if games.empty:
        return []
    today = today or date.today()
    games = games[~games["is_final"].astype(bool)]
    dates = pd.to_datetime(games["game_date"]).dt.date
    soon = games[(dates >= today) & (dates <= today + timedelta(days=UPCOMING_DAYS))]
    flagged: list[str] = []
    g: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for g in soon.itertuples():
        if g.opponent in threat_teams:
            flagged.append(f"{pd.to_datetime(g.game_date).strftime('%b %d')} vs {g.opponent}")
    return flagged


def _title(skill: str, direction: str, our_side: str, pctile: float) -> str:
    rank = ordinal(round(pctile))
    if skill == "turnovers" and our_side == "offense":
        return f"Turnovers: ball security ({rank} percentile)"
    if direction == "their_offense":
        return f"{_name(skill)}: defending it ({rank} percentile)"
    return f"{_name(skill)}: relying on it ({rank} percentile for use)"


def _beware(season: str, team: str, style, skills, rot, team_id: int) -> None:
    section("Beware", glossary.TERMS["Beware"])
    if not (style["team_id"] == team_id).any():
        st.markdown("No scouting rows for this team this season.")
        return
    weak = sc.weaknesses(style, team_id)
    if weak.empty:
        st.markdown("No skill falls in the league's bottom third, and no reliance stands out.")
        return
    real_teams: set[str] = set()
    w: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for w in weak.itertuples():
        w_series = pd.Series(w._asdict())
        p = sc.punishers(style, skills, rot, team_id, w_series)
        shown = p[p["label"] != sc.NONE]
        title = _title(w.skill, w.direction, w.our_side, w.our_pctile)
        with st.expander(title, expanded=False):
            if shown.empty:
                st.markdown("No team looks likely to punish this right now.")
                continue
            real_teams |= set(shown.loc[shown["label"] == sc.REAL, "team_abbreviation"])
            st.dataframe(
                pd.DataFrame(
                    {
                        "Team": shown["team_abbreviation"],
                        "Label": shown["label"],
                        "Capable rotation players": [", ".join(c) for c in shown["capable"]],
                        "Mismatch": shown["mismatch"],
                        "Why": [
                            sc.flag_sentence(str(r.label), str(r.team_abbreviation), str(w.skill))
                            for r in shown.itertuples()
                        ],
                    }
                ),
                hide_index=True,
                width="stretch",
                row_height=ROW_HEIGHT,
                column_config={
                    "Mismatch": st.column_config.NumberColumn(
                        help="Their percentile at it minus yours. Bigger is a bigger gap.",
                        format="%.0f",
                    )
                },
            )
    flagged = _upcoming_threats(season, team, real_teams)
    if flagged:
        st.markdown("**Coming up against a Real threat:** " + " · ".join(flagged))


def render_scouting(season: str, standings: pd.DataFrame) -> None:
    """The Scouting tab for one team-season."""
    if not data.scouting_available():
        st.info("Scouting data arrives with the next data refresh.")
        return
    if season < SCOUTING_FIRST_SEASON:
        st.info(f"Scouting data starts in {SCOUTING_FIRST_SEASON}. Pick a later season.")
        return
    row = _pick_team(standings)
    team_id, team = int(row["team_id"]), str(row["team"])
    style = data.team_style(season)
    if style.empty:
        st.info("No scouting data for this season yet.")
        return
    skills = data.player_skill(season)
    rot = sc.rotation(data.player_games(season))
    if sc.is_early_season(data.team_games_played(season, team_id)):
        st.warning("Early season: rankings still move a lot.")
    _identity(season, style, skills, rot, team_id, len(standings))
    _strengths(style, team_id)
    _beware(season, team, style, skills, rot, team_id)
    st.caption(CAVEAT)
