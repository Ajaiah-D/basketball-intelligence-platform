"""The Teams page's Scouting tab: one team's identity, strengths and the
Weaknesses table (where it leaks, and who can likely punish each leak), and the
upcoming games whose play types line up against it on observed
numbers. Logic lives in
lib/scouting.py; this module only lays it out."""

from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from core.constants import SCOUTING_FIRST_SEASON
from core.fmt import ordinal
from dashboard.lib import glossary
from dashboard.lib import scouting as sc
from dashboard.lib import theme as T
from dashboard.lib.data import schedule as schedule_data
from dashboard.lib.data import scouting as data
from dashboard.lib.data.core import CACHE_TTL_SECONDS, warehouse_path, warehouse_version
from dashboard.lib.widget_state import choice
from dashboard.views.teams.common import ROW_HEIGHT, TEAM_PICK_KEY, section

UPCOMING_DAYS = 14
CAVEAT = (
    "Every flag is a likelihood from season numbers, not a prediction. "
    "Doesn't know who is injured or resting."
)
NO_COLLISIONS = (
    f"No upcoming game in the next {UPCOMING_DAYS} days lines up against you on these numbers."
)
COLLISION_CAPTION = (
    f"Flagged when they run the play {sc.COLLISION_MIN_POSS_PG:g}+ times a game at or above "
    f"league points per possession, and you allow at least {sc.COLLISION_LEAK_MIN:g} above "
    "league. Season-to-date numbers. This is separate from the Weaknesses tables, which rank by "
    "league percentile."
)
PLAY_TYPE_NOTE = "Play types are season totals; the NBA publishes no date range for them."
PCTILE_KEY = (
    "How to read a percentile: 100 is the top of the league, 50 the middle, 0 the bottom. "
    "The 83rd percentile beats 83% of teams, about 6th of 30. The line in each bar marks the middle."
)


def _pick_team(standings: pd.DataFrame) -> pd.Series:
    names = standings["team_name"].tolist()
    choice(TEAM_PICK_KEY, names)
    pick = st.selectbox("Team", names, label_visibility="collapsed", key=TEAM_PICK_KEY)
    return standings[standings["team_name"] == pick].iloc[0]


def _name(skill: str) -> str:
    return sc.SKILL_NAMES.get(skill, skill)


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def _rotation(season: str, path: str, version: int) -> pd.DataFrame:
    # path and version are only there to be part of the cache key.
    return sc.rotation(data.player_games(season))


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
            "League avg %": league.reindex(mine.index).round(1).values,
            "Rank by use": mine["frequency_pctile"].values,
            "Runs it most": [", ".join(who.get(s, [])) for s in mine.index],
        }
    ).sort_values("Share %", ascending=False)
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        row_height=ROW_HEIGHT,
        column_config={
            "Share %": st.column_config.NumberColumn(
                help="Share of this team's possessions (play types) or shots (zones)."
            ),
            "League avg %": st.column_config.NumberColumn(
                help="The same share averaged over all 30 teams."
            ),
            "Rank by use": st.column_config.ProgressColumn(
                "How much they use it",
                help="Use percentile: 100 = uses it the most in the league, 50 = league middle.",
                format="%.0f",
                min_value=0,
                max_value=100,
                color=T.DARK["BRAND"],
            ),
        },
    )
    st.caption(PLAY_TYPE_NOTE)


def pctile_bar(name: str, pctile: float, n_teams: int, measured: str = "") -> str:
    """One labelled bar: the name, a bar filled to the percentile with a tick
    at the league middle, "83rd pct · 6th of 30", and under it the measured
    number the percentile comes from."""
    p = max(0.0, min(100.0, float(pctile)))
    rank = sc.league_rank(p, n_teams)
    return (
        f'<div class="bip-pct"><span>{html.escape(name)}</span>'
        f'<span class="bip-pct-num"><b>{ordinal(round(p))}</b> pct · {ordinal(rank)} of {n_teams}'
        "</span>"
        f'<span class="bip-pct-track"><span class="bip-pct-fill" style="width:{p:.0f}%"></span>'
        '<span class="bip-pct-mid"></span></span>'
        + (f'<span class="bip-pct-raw">{html.escape(measured)}</span>' if measured else "")
        + "</div>"
    )


def _strengths(style: pd.DataFrame, team_id: int) -> None:
    section("Strengths", "The team's best skills by league percentile.")
    n_teams = int(style["team_id"].nunique())
    league = sc.league_efficiency(style)
    cols = st.columns(2)
    for col, side, title in (
        (cols[0], "offense", "On offense: what they do well"),
        (cols[1], "defense", "On defense: what they stop well"),
    ):
        top = sc.strengths(style, team_id, side)
        rows = [f"<b>{title}</b>"]
        r: Any  # itertuples() rows: pandas-stubs types each field as any scalar
        for r in top.itertuples():
            measured = sc.measure_text(
                side, r.skill_group, r.skill, r.efficiency, league[(side, r.skill)]
            )
            rows.append(
                pctile_bar(sc.side_name(side, r.skill), r.efficiency_pctile, n_teams, measured)
            )
        col.markdown("".join(rows), unsafe_allow_html=True)
    st.caption(PCTILE_KEY)


def _upcoming_games(season: str, team: str, today: date | None = None) -> list[tuple[date, str]]:
    """(date, opponent) for unplayed games from today through UPCOMING_DAYS ahead."""
    games = schedule_data.team_schedule(season, team)
    if games.empty:
        return []
    today = today or date.today()
    games = games[~games["is_final"].astype(bool)]
    dates = pd.to_datetime(games["game_date"]).dt.date
    soon = games[(dates >= today) & (dates <= today + timedelta(days=UPCOMING_DAYS))]
    out: list[tuple[date, str]] = []
    g: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for g in soon.itertuples():
        out.append((pd.to_datetime(g.game_date).date(), str(g.opponent)))
    return out


def collision_line(
    game_date: date, opponent: str, collisions: pd.DataFrame, who: dict[str, list[str]]
) -> str:
    """One game's line: each play type that lines up, with the numbers that
    decided it."""
    parts = []
    c: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for c in collisions.itertuples():
        text = (
            f"{_name(c.skill)}: {opponent} run it {c.their_poss_pg:.1f} times a game at "
            f"{c.their_ppp:.2f} points per possession (league {c.league_off_ppp:.2f}); "
            f"you allow {c.our_allowed:.2f} (league {c.league_def_ppp:.2f}, "
            f"{c.our_allowed - c.league_def_ppp:+.2f})."
        )
        names = who.get(c.skill, [])
        if names:
            text += f" Who runs it: {', '.join(names)}."
        parts.append(f"{text} Through {c.their_games} and {c.our_games} games.")
    return f"{game_date:%b} {game_date.day} vs {opponent} · " + " ".join(parts)


def upcoming_collision_lines(
    games: list[tuple[date, str]],
    style: pd.DataFrame,
    skills: pd.DataFrame,
    rot: pd.DataFrame,
    team_id: int,
) -> list[str]:
    """A line for each game with at least one play type that lines up."""
    ids = dict(zip(style["team_abbreviation"], style["team_id"], strict=False))
    lines: list[str] = []
    for game_date, opponent in games:
        if opponent not in ids:
            continue
        opp_id = int(ids[opponent])
        hits = sc.game_collisions(style, team_id, opp_id)
        if hits.empty:
            continue
        who = sc.carriers(skills, rot, opp_id)
        lines.append(collision_line(game_date, opponent, hits, who))
    return lines


def _upcoming(
    season: str,
    team: str,
    style: pd.DataFrame,
    skills: pd.DataFrame,
    rot: pd.DataFrame,
    team_id: int,
) -> None:
    lines = upcoming_collision_lines(_upcoming_games(season, team), style, skills, rot, team_id)
    if not lines:
        st.markdown(NO_COLLISIONS)
        return
    section("Coming up: plays that line up against you")
    for line in lines:
        st.markdown("- " + line)
    st.caption(COLLISION_CAPTION)


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def _beware_data(season: str, team_id: int, path: str, version: int) -> list[dict[str, Any]]:
    """Each leak of the team with the teams that could punish it (the
    labelled rows, No threat left out). Plays the team only leans on are left
    out: the teams that take those away are just the league's top third of
    defenses, about ten every time. Plain data, so reruns of the page skip the
    work; path and version are only there to be part of the cache key."""
    style = data.team_style(season)
    skills = data.player_skill(season)
    rot = _rotation(season, path, version)
    league = sc.league_efficiency(style)
    out: list[dict[str, Any]] = []
    w: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for w in sc.weaknesses(style, team_id).itertuples():
        if not is_leak(str(w.direction), str(w.skill)):
            continue
        p = sc.punishers(style, skills, rot, team_id, pd.Series(w._asdict()))
        out.append(
            {
                "skill": str(w.skill),
                "direction": str(w.direction),
                "our_side": str(w.our_side),
                "our_pctile": float(w.our_pctile),
                "measured": sc.measure_text(
                    w.our_side, w.skill_group, w.skill, w.our_value, league[(w.our_side, w.skill)]
                ),
                "shown": p[p["label"] != sc.NONE].reset_index(drop=True),
            }
        )
    return out


def is_leak(direction: str, skill: str) -> bool:
    """A leak: something the team defends badly, or loose ball security (the
    rest of weaknesses() is plays the team leans on)."""
    return direction == "their_offense" or skill == "turnovers"


def _leak_name(w: dict[str, Any]) -> str:
    return sc.side_name(w["our_side"], w["skill"])


def weakness_table(leaks: list[dict[str, Any]], n_teams: int) -> pd.DataFrame:
    """One row per leak, naming the teams that can likely punish it. The
    percentile stays a number so the grid can draw it as a bar."""
    return pd.DataFrame(
        {
            "Struggles with": [_leak_name(w) for w in leaks],
            "Measured": [w["measured"][:1].upper() + w["measured"][1:] for w in leaks],
            "Your percentile": [round(w["our_pctile"]) for w in leaks],
            "League rank": [
                f"{ordinal(sc.league_rank(w['our_pctile'], n_teams))} of {n_teams}" for w in leaks
            ],
            "Who can punish it": [sc.threat_summary(w["shown"]) for w in leaks],
        }
    )


PCTILE_BAR = st.column_config.ProgressColumn(
    help="100 = best in the league, 50 = middle, 0 = worst.",
    color=T.DARK["BRAND"],  # orange marks numbers; a grid cell needs a real colour
    format="%.0f",
    min_value=0,
    max_value=100,
)


def detail_table(w: dict[str, Any]) -> pd.DataFrame:
    """Every team that can likely punish one weakness, with its players."""
    shown = w["shown"]
    # Their defense against a play type or zone has no player data.
    has_players = w["skill"] in sc.PERSONNEL_SKILLS[w["direction"]]
    return pd.DataFrame(
        {
            "Team": shown["team_abbreviation"],
            "Label": shown["label"],
            "Their percentile": [round(v) for v in shown["their_eff_pctile"]],
            "Capable rotation players": [", ".join(c) for c in shown["capable"]],
            "Why": [
                sc.flag_sentence(str(r.label), str(r.team_abbreviation), w["skill"], has_players)
                for r in shown.itertuples()
            ],
        }
    )


def _beware(season: str, style: pd.DataFrame, team_id: int) -> None:
    section(
        "Weaknesses",
        "Where the team ranks in the league's bottom third. Pick one below the table to see "
        "who can punish it.",
    )
    if not (style["team_id"] == team_id).any():
        st.markdown("No scouting rows for this team this season.")
        return
    leaks = _beware_data(season, team_id, str(warehouse_path()), warehouse_version())
    if not leaks:
        st.markdown("Nothing on defense or ball security falls in the league's bottom third.")
        return
    n_teams = int(style["team_id"].nunique())
    st.dataframe(
        weakness_table(leaks, n_teams),
        hide_index=True,
        width="stretch",
        row_height=ROW_HEIGHT,
        column_config={"Your percentile": PCTILE_BAR},
    )
    st.caption(glossary.TERMS["Beware"])
    names = [_leak_name(w) for w in leaks]
    pick = st.pills("See who can punish", names, key=f"scout_leak_pick_{team_id}")
    if pick is None:
        return
    picked = leaks[names.index(pick)]
    if picked["shown"].empty:
        st.markdown("No team looks likely to punish this right now.")
        return
    st.dataframe(
        detail_table(picked),
        hide_index=True,
        width="stretch",
        row_height=ROW_HEIGHT,
        column_config={"Their percentile": PCTILE_BAR},
    )


def _glossary() -> None:
    """The tab's terms behind one button, so they're there without taking room."""
    with st.popover("Glossary", icon=":material/menu_book:", width="stretch"):
        for heading, entries in glossary.SCOUTING:
            lines = "\n".join(f"- **{term}:** {text}" for term, text in entries)
            st.markdown(f"**{heading}**\n\n{lines}")


def render_scouting(season: str, standings: pd.DataFrame) -> None:
    """The Scouting tab for one team-season."""
    if not data.scouting_available():
        st.info("Scouting data arrives with the next data refresh.")
        return
    if season < SCOUTING_FIRST_SEASON:
        st.info(f"Scouting data starts in {SCOUTING_FIRST_SEASON}. Pick a later season.")
        return
    pick_col, glossary_col = st.columns([5, 1])
    with pick_col:
        row = _pick_team(standings)
    with glossary_col:
        _glossary()
    team_id, team = int(row["team_id"]), str(row["team"])
    style = data.team_style(season)
    if style.empty:
        st.info("No scouting data for this season yet.")
        return
    skills = data.player_skill(season)
    rot = _rotation(season, str(warehouse_path()), warehouse_version())
    if sc.is_early_season(data.team_games_played(season, team_id)):
        st.warning("Early season: rankings still move a lot.")
    _identity(season, style, skills, rot, team_id, len(standings))
    _strengths(style, team_id)
    _beware(season, style, team_id)
    _upcoming(season, team, style, skills, rot, team_id)
    st.caption(CAVEAT)
