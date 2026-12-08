"""The Players page's Player tab: one player in depth, at one season or
across his career, laid out as one titled section per question.

  Season:  header, summary tiles, Season by season, Game by game, Shooting,
           Advanced, Game log
  Career:  header, summary tiles, Season by season, Career trajectory and
           the career tiles

Season by season is his every season in the All players table's column sets
(Basic, Shooting, Advanced), picked with the same control.

The player is the one the search, a click on an All players row or another
page chose (search.PLAYER_ID_KEY / PLAYER_SEASON_KEY). When nobody has been
chosen yet it is the top row of the All players table, at the table's scope
(a career table opens his career, as a click on that row would), then the
sidebar season's top scorer. A chosen player follows the sidebar season to
any season he played; for one he didn't, he stays at his own season, and a
line under his name says so.
"""

from __future__ import annotations

import html
from datetime import date
from typing import NamedTuple

import pandas as pd
import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from core.constants import ADVANCED_STATS_FIRST_SEASON, COMPLETE_BOX_SCORE_FIRST_SEASON
from dashboard.lib import bio, glossary, media, viz
from dashboard.lib import theme as T
from dashboard.lib.advanced_metrics import COMPARE_METRICS, advanced_percentiles, minutes_floor
from dashboard.lib.data import advanced, players
from dashboard.lib.defense_metrics import (
    FOULS_ROLE_NOTE,
    LOWER_IS_BETTER,
    defense_percentiles,
    missing_sources,
    on_off_note,
)
from dashboard.lib.stats import ShootingRank, percentile_of, qualification_threshold
from dashboard.lib.widget_state import choice, table_key
from dashboard.views.players import game_log, table
from dashboard.views.players.search import (
    PLAYER_ID_KEY,
    PLAYER_PICKED_AT_KEY,
    PLAYER_SCOPE_KEY,
    PLAYER_SEASON_KEY,
)

# The career trajectory's stat picker.
CAREER_TREND_KEY = "players_career_stat"
# The season-by-season table's column-set picker: the All players table's
# sets (table.COLUMN_SETS), with a key of its own, since a player can be
# offered a set the table isn't (Advanced in Career scope).
STATS_COLUMNS_KEY = "players_player_columns"
# The season-by-season table's key is this plus the column set.
STATS_TABLE_KEY = "players_player_stats"
# The tab's widgets, which the page keeps as they were while another tab is
# open (table.keep_filters), so Player (Career) -> Compare -> Player comes
# back on Career with the same stat picked.
KEPT_KEYS = [PLAYER_SCOPE_KEY, game_log.TREND_KEY, CAREER_TREND_KEY, STATS_COLUMNS_KEY]

# The comparison metrics the Advanced section ranks. TS% is left out: the
# Shooting section above already ranks it, among players over a shot-volume
# floor rather than the minutes floor, and two percentiles for one stat
# would read as a contradiction.
ADVANCED_SECTION_METRICS = [m for m in COMPARE_METRICS if m != "TS%"]

# label -> (column, running-average weight, is it a rate). Counting stats
# weight by games and draw as bars; TS% weights by the shot volume behind it
# and draws as dots, since a percentage does not belong on a zero baseline.
TREND_STATS = {
    "PPG": ("ppg", "gp", False),
    "RPG": ("rpg", "gp", False),
    "APG": ("apg", "gp", False),
    "3PM/g": ("tpg", "gp", False),
    "TS%": ("ts_pct", "shot_poss", True),
}


class _Ranked(NamedTuple):
    """How one shooting percentage is ranked."""

    label: str
    pct_col: str
    # Only players with at least `floor` of these attempts in a full season
    # are ranked, and ranked against (shooting_floors scales it down for a
    # season under way).
    volume_col: str
    floor: int
    # His attempts per game and the league's figure, where there is one.
    attempts_col: str | None
    league_col: str | None


# Shooting percentiles are measured against players who actually shoot that
# often. A league average answers "above or below"; it cannot tell you that
# 36% from three is roughly league-median while 40% is near the top.
SHOOTING_RANKS = [
    _Ranked("FG%", "fg_pct", "fga_total", 300, "fga_pg", "fg_pct"),
    _Ranked("3P%", "fg3_pct", "tpa_total", 100, "tpa_pg", "fg3_pct"),
    _Ranked("FT%", "ft_pct", "fta_total", 100, "fta_pg", "ft_pct"),
    # True shooting counts field goals and free throws together, so it has
    # no one attempts figure, and the league table has no true shooting.
    _Ranked("TS%", "ts_pct", "fga_total", 300, None, None),
]


# stats.qualification_threshold's games floor for a full season.
_FULL_SEASON_GAMES = 25


def shooting_floors(pool: pd.DataFrame) -> dict[str, int]:
    """The attempts floor for each SHOOTING_RANKS percentage in the season
    whose players are `pool`. A season under way asks for the same share of
    each floor as its games floor asks of a full season's 25 games
    (stats.qualification_threshold): nobody has 300 field goal attempts in
    the first weeks, and a fixed floor would rank nobody until December."""
    share = qualification_threshold(pool) / _FULL_SEASON_GAMES if len(pool) else 1.0
    return {r.label: max(1, round(r.floor * min(1.0, share))) for r in SHOOTING_RANKS}


def _number(v) -> float | None:
    """`v` as a float, or None when it is missing."""
    return None if v is None or pd.isna(v) else float(v)


def rank_shooting(row: pd.Series, pool: pd.DataFrame, league: pd.Series) -> list[ShootingRank]:
    """Each SHOOTING_RANKS percentage of `row` ranked among the players in
    `pool` over the same attempts floor (shooting_floors), with his attempts
    per game and the `league` figure. A percentage he is under the floor for
    is left out."""
    floors = shooting_floors(pool)
    out = []
    for r in SHOOTING_RANKS:
        floor = floors[r.label]
        value = _number(row.get(r.pct_col))
        if value is None or (_number(row.get(r.volume_col)) or 0) < floor:
            continue
        qualified = pool[pool[r.volume_col] >= floor][r.pct_col]
        rank = percentile_of(qualified, value, higher_is_better=True)
        if rank is None:
            continue
        out.append(
            ShootingRank(
                r.label,
                rank,
                value,
                _number(row.get(r.attempts_col)) if r.attempts_col else None,
                _number(league.get(r.league_col)) if r.league_col else None,
            )
        )
    return out


def shooting_percentiles(season: str, row: pd.Series) -> list[ShootingRank]:
    """rank_shooting against `season`'s players and league figures."""
    return rank_shooting(
        row, players.player_season_stats(season), players.league_shooting_averages(season)
    )


def _fmt(v, suffix=""):
    return f"{v:.1f}{suffix}" if v == v else "-"


def _title_row(title: str) -> DeltaGenerator:
    """An h4 section title with room on its right, on the same row, for the
    section's control (a stat picker). Under 640px wide Streamlit stacks the
    two, and the control sits just under the title."""
    t, p = st.columns([3, 2], vertical_alignment="center")
    t.markdown(f"#### {title}")
    return p


def _bio_line(player_id: int, career: bool, season_age) -> str:
    """The muted line under his name (lib.bio.bio_line), or "" without a
    bio. In Season scope the age is his age that season; in Career scope it
    is his age today for an active player and left out for a retired one."""
    b = players.player_bio(player_id)
    if b is None:
        return ""
    if career:
        age = bio.age_now(b.get("birthdate"), date.today()) if b.get("is_active") else None
    else:
        age = None if pd.isna(season_age) else int(season_age)
    return bio.bio_line(b, age)


def _player_header(row, career: bool, season: str, row_season: str, head: DeltaGenerator) -> None:
    """Avatar, name and team chip (into `head`, beside the Season / Career
    toggle), the six KPI tiles and the small-sample note."""
    tc = T.team_color(row.team)
    chip_text = (
        f"{row.team} &middot; {row.seasons} seasons &middot; {row.gp} GP"
        if career
        else f"{row.team_label} &middot; {row.gp} GP &middot; {row.mpg:.1f} MPG"
        + (f" &middot; {row_season}" if row_season != season else "")
    )
    line = _bio_line(int(row.player_id), career, getattr(row, "age", None))
    bio_html = (
        f'<div style="color:{T.INK_2};font-size:.85rem;margin-top:.35rem">{html.escape(line)}</div>'
        if line
        else ""
    )
    head.markdown(
        f'<div style="display:flex;align-items:center;gap:14px;margin:.4rem 0 .8rem 0">'
        f"{media.avatar_html(int(row.player_id), row.player, size=84, ring=tc)}"
        f'<div><span style="font-size:1.6rem;font-weight:800;letter-spacing:-.02em">'
        f"{row.player}</span><br>"
        f"{T.chip(chip_text, tc)}"
        f"{bio_html}"
        f"</div></div>",
        unsafe_allow_html=True,
    )
    tiles = st.columns(6)
    for col, (label, val, sub) in zip(
        tiles,
        [
            ("PPG", _fmt(row.ppg), f"{row.pts_total:,} career pts" if career else ""),
            ("RPG", _fmt(row.rpg), ""),
            ("APG", _fmt(row.apg), ""),
            ("FG%", _fmt(row.fg_pct), f"on {_fmt(row.fga_pg)} FGA/g"),
            ("3P%", _fmt(row.fg3_pct), f"on {_fmt(row.tpa_pg)} 3PA/g ({row.tpa_total} total)"),
            ("TS%", _fmt(row.ts_pct), "true shooting"),
        ],
        strict=True,
    ):
        col.markdown(
            T.kpi(label, val, sub, help=glossary.TERMS.get(label, "")), unsafe_allow_html=True
        )

    if row.tpa_total and row.tpa_total < 50 and row.fg3_pct == row.fg3_pct:
        when = "across a whole career" if career else "all season"
        st.caption(
            f"Note: {row.player}'s 3P% comes from only {row.tpa_total} "
            f"attempts {when} - treat it as noise, not a skill signal."
        )


def _career_detail(row) -> None:
    picker = _title_row("Career trajectory")
    stat_label = choice(CAREER_TREND_KEY, list(TREND_STATS))
    picker.segmented_control(
        "Stat",
        list(TREND_STATS),
        required=True,
        label_visibility="collapsed",
        key=CAREER_TREND_KEY,
    )
    stat_col, weight_col, is_rate = TREND_STATS[stat_label]
    bk = players.player_season_breakdown(int(row.player_id))
    st.plotly_chart(
        viz.career_trend(bk, stat_col, stat_label, weight=weight_col, as_rate=is_rate),
        config=viz.PLOTLY_CONFIG,
        width="stretch",
    )
    st.caption(
        "One mark per season: his average that season. The line is his career "
        "average to date."
        + (
            " True shooting weights the running average by shot volume, so a "
            "short season does not count the same as a full one. Any season the "
            "source has no attempt totals for is left out rather than drawn as zero."
            if stat_label == "TS%"
            else ""
        )
    )

    s1, s2, s3, s4 = st.columns(4)
    s1.markdown(
        T.kpi("Career high", f"{row.career_high}", "points in a game"), unsafe_allow_html=True
    )
    s2.markdown(T.kpi("Seasons", f"{row.seasons}", row.span), unsafe_allow_html=True)
    s3.markdown(T.kpi("Total points", f"{row.pts_total:,}"), unsafe_allow_html=True)
    s4.markdown(T.kpi("Record in games", f"{row.wins}-{row.gp - row.wins}"), unsafe_allow_html=True)


def advanced_unavailable(history: pd.DataFrame) -> str:
    """Why his season-by-season table can't offer the Advanced set, or ""
    when it can. `history` is data.players.player_season_history."""
    if not advanced.marts_available():
        return "Advanced stats are not in this copy of the warehouse yet."
    if not set(history["season"]) & set(advanced.advanced_seasons()):
        return (
            f"Advanced stats start in {COMPLETE_BOX_SCORE_FIRST_SEASON}, and every season "
            "he played is earlier: those box scores are missing the rebounds, turnovers "
            "and shot attempts they need."
        )
    return ""


def season_lines(player_id: int, columns: str) -> tuple[pd.DataFrame, bool]:
    """His rows for the season-by-season table in the column set `columns`
    (one of table.COLUMN_SETS), newest first, and whether any has the NBA's
    official advanced figures.

    Basic and Shooting end with a Career line when he played more than one
    season (data.players.player_career_stats: percentages from career
    totals, as the All players table's Career scope has them). Advanced has
    no career line, since its metrics are per season, and leaves a season
    before complete box scores blank, as the All players table withholds
    the set for it."""
    history = players.player_season_history(player_id)
    if columns == "Defense":
        defense = players.player_defense_history(player_id)
        keep = [c for c in table.DEFENSE_COLS if c in defense.columns]
        return history.merge(defense[["season", *keep]], on="season", how="left"), False
    if columns == "Advanced":
        adv = advanced.player_advanced_history(player_id)
        adv = adv[adv["season"].isin(advanced.advanced_seasons())]
        # An older warehouse may lack a column; it is left out, not an error.
        keep = [c for c in table.MART_COLS if c in adv.columns]
        merged = history.merge(adv[["season", *keep]], on="season", how="left")
        official = adv.get("has_official_advanced")
        return merged, official is not None and bool(official.fillna(False).any())
    career = players.player_career_stats()
    mine = career[career["player_id"] == player_id]
    if len(mine) and int(mine["seasons"].iloc[0]) > 1:
        line = mine.assign(season="Career", team_label=f"{int(mine['seasons'].iloc[0])} seasons")
        shared = [c for c in history.columns if c in line.columns]
        history = pd.concat([history, line[shared]], ignore_index=True)
    return history, False


def _season_by_season(player_id: int) -> None:
    """His every season (and career) in the All players table's column sets,
    picked with the same control, so the stats the table shows for the
    league are here for him."""
    no_advanced = advanced_unavailable(players.player_season_history(player_id))
    unavailable = {
        "Advanced": bool(no_advanced),
        "Defense": not players.defense_available(),
    }
    sets = [s for s in table.COLUMN_SETS if not unavailable.get(s)]
    picker = _title_row("Season by season")
    columns = choice(STATS_COLUMNS_KEY, sets)
    # required: a click on the chosen set keeps it rather than clearing it.
    picker.segmented_control(
        "Columns",
        sets,
        required=True,
        label_visibility="collapsed",
        key=STATS_COLUMNS_KEY,
        help="Which stats the table shows",
    )
    view, has_official = season_lines(player_id, columns)
    # The set's columns with the season in place of the player's name.
    cols = ["season", *(c for c in table.stat_columns(columns, has_official) if c != "player")]
    cols = [c for c in cols if c in view.columns]
    st.dataframe(
        view[cols],
        hide_index=True,
        # About ten seasons, or just the rows there are.
        height=min(420, (len(view) + 1) * 38 + 3),
        row_height=38,
        column_config=table.column_config(view, columns)
        | {"season": st.column_config.TextColumn("Season", width="small")},
        key=table_key(STATS_TABLE_KEY, columns),
    )
    if columns == "Defense":
        st.caption(
            "One row per season, newest first, with no career line. Seasons before "
            f"{ADVANCED_STATS_FIRST_SEASON} have only steals, blocks and fouls. "
            + table.defense_caption()
        )
        return
    if columns == "Advanced":
        st.caption(
            "One row per season, newest first. Advanced stats are per season, so there "
            f"is no career line, and a season before {COMPLETE_BOX_SCORE_FIRST_SEASON} "
            "is blank."
            + (
                " Net rating and PIE are official NBA figures; everything else is "
                "computed from box scores."
                if has_official
                else " All metrics are computed from box scores."
            )
        )
        return
    st.caption(
        "One row per season, newest first; a traded player's season covers every team."
        + (
            " The Career line's percentages come from career totals."
            if (view["season"] == "Career").any()
            else ""
        )
        + (
            " Percentages are shown next to their attempt volume (FGA / 3PA / FTA)."
            if columns == "Shooting"
            else ""
        )
    )
    if no_advanced:
        st.caption(no_advanced)


def _game_tiles(games: pd.DataFrame) -> None:
    """Home and away scoring, the season high and his teams' record in his games."""
    home = games[~games.is_away]
    away = games[games.is_away]
    s1, s2, s3, s4 = st.columns(4)
    s1.markdown(
        T.kpi("Home PPG", f"{home.pts.mean():.1f}" if len(home) else "-"), unsafe_allow_html=True
    )
    s2.markdown(
        T.kpi("Away PPG", f"{away.pts.mean():.1f}" if len(away) else "-"), unsafe_allow_html=True
    )
    s3.markdown(T.kpi("Season high", f"{games.pts.max():.0f}"), unsafe_allow_html=True)
    s4.markdown(
        T.kpi("Record in games", f"{int(games.is_win.sum())}-{int((~games.is_win).sum())}"),
        unsafe_allow_html=True,
    )


def _shooting(row, row_season: str) -> None:
    """His shooting percentages ranked among qualified shooters, in one chart."""
    floors = shooting_floors(players.player_season_stats(row_season))
    rule = f"{floors['FG%']}+ FGA (FG%, TS%), {floors['3P%']}+ 3PA, {floors['FT%']}+ FTA"
    full = {r.label: r.floor for r in SHOOTING_RANKS}
    if floors != full:
        rule += f"; a full season asks for {full['FG%']} / {full['3P%']} / {full['FT%']}"
    ranks = shooting_percentiles(row_season, row)
    if not ranks:
        st.caption(f"Too few attempts to rank. Ranking needs {rule}.")
        return
    st.plotly_chart(
        viz.shooting_percentiles_chart(ranks), config=viz.PLOTLY_CONFIG, width="stretch"
    )
    st.caption(
        f"Ranked among the season's players with {rule}. League figures are "
        "volume-weighted: all makes over all attempts."
    )


def _advanced(row, row_season: str) -> None:
    """The advanced profile (ADVANCED_SECTION_METRICS as percentiles),
    against players over the season's minutes floor."""
    if not advanced.marts_available():
        st.caption("No advanced stats in this copy of the warehouse yet.")
        return
    if row_season not in advanced.advanced_seasons():
        st.caption(
            f"No advanced stats for {row_season}: they start in "
            f"{COMPLETE_BOX_SCORE_FIRST_SEASON}, the first season with complete box scores."
        )
        return
    season_pool = advanced.player_advanced(row_season)
    floor = minutes_floor(season_pool)
    mine = season_pool[season_pool["player_id"] == int(row.player_id)]
    if mine.empty:
        st.caption(f"No advanced stats for him in {row_season}.")
        return
    me = mine.iloc[0]
    if me["minutes"] < floor:
        st.caption(f"Under {floor} minutes: too few to rank.")
        return
    pool = season_pool[season_pool["minutes"] >= floor]
    st.plotly_chart(
        viz.percentile_bars(
            [r for r in advanced_percentiles(me, pool) if r[0] in ADVANCED_SECTION_METRICS],
            axis_title=f"Percentile among players with {floor}+ minutes",
        ),
        config=viz.PLOTLY_CONFIG,
        width="stretch",
    )
    # Only a ranked metric where lower is better needs saying so.
    lower = " Lower is better for TOV%." if "TOV%" in ADVANCED_SECTION_METRICS else ""
    st.caption(
        f"Percentile among players with {floor}+ minutes this season; the number "
        f"is the raw value.{lower}"
    )


def _defense(row, row_season: str) -> None:
    """His defense as percentiles (lib.defense_metrics), against players over
    the season's minutes floor, with a line for each tracking source the
    season predates."""
    if not players.defense_available():
        st.caption("Defense stats arrive with the next data refresh.")
        return
    if int(row_season[:4]) < int(ADVANCED_STATS_FIRST_SEASON[:4]):
        st.caption(
            f"Defense stats start in {ADVANCED_STATS_FIRST_SEASON}, the first season "
            "with official defensive ratings."
        )
        return
    season_pool = players.player_defense(row_season)
    floor = minutes_floor(season_pool)
    mine = season_pool[season_pool["player_id"] == int(row.player_id)]
    if mine.empty:
        st.caption(f"No defense stats for him in {row_season}.")
        return
    me = mine.iloc[0]
    if me["minutes"] < floor:
        st.caption(f"Under {floor} minutes: too few to rank.")
        return
    pool = season_pool[season_pool["minutes"] >= floor]
    ranks = defense_percentiles(me, pool)
    st.plotly_chart(
        viz.percentile_bars(ranks, axis_title=f"Percentile among players with {floor}+ minutes"),
        config=viz.PLOTLY_CONFIG,
        width="stretch",
    )
    shown = {label for label, _, _ in ranks}
    reversed_here = [label for label in LOWER_IS_BETTER if label in shown]
    notes = [
        f"Percentile among players with {floor}+ minutes this season; the number is the raw value."
    ]
    if reversed_here:
        notes.append(
            "Lower is better for " + ", ".join(reversed_here) + ", so those are ranked in "
            "reverse: a longer bar is always better."
        )
    if "Fouls/36" in shown:
        notes.append(FOULS_ROLE_NOTE)
    rim_fga = me.get("rim_fga")
    if rim_fga is not None and rim_fga == rim_fga:
        notes.append(f"He was the closest defender on {int(rim_fga):,} shots at the rim.")
    notes.extend(missing_sources(row_season))
    missing_on_off = on_off_note(me, row_season)
    if missing_on_off:
        notes.append(missing_on_off)
    st.caption(" ".join(notes))


def _season_detail(row, row_season: str) -> None:
    # A warehouse published before mart_player_game has no games to list:
    # one notice, and the season-level sections still draw.
    has_games = players.player_games_available()
    games = players.player_games(int(row.player_id), row_season) if has_games else None
    figures = game_log.season_figures(row)

    picker = _title_row("Game by game")
    if games is None:
        st.info("The game log and game-by-game trend arrive with the next data refresh.")
    else:
        game_log.render_trend(games, figures, game_log.trend_picker(games, picker))

    st.markdown("#### Shooting")
    _shooting(row, row_season)

    st.markdown("#### Advanced")
    _advanced(row, row_season)

    st.markdown("#### Defense")
    _defense(row, row_season)

    if games is not None:
        st.markdown("#### Game log")
        _game_tiles(games)
        game_log.render_game_log(games, figures)


class Pick(NamedTuple):
    """The player the Player and Similar players tabs show, and at which season."""

    player_id: int
    season: str
    # For a default player (nobody chosen yet), whether the table he came
    # from was a career table; None for a chosen player, whose scope is the
    # toggle's.
    table_career: bool | None


def _played(player_id: int, season: str) -> bool:
    """Whether `player_id` has a line in `season`."""
    return player_id in set(players.player_season_stats(season)["player_id"])


def picked_player(default_rows: pd.DataFrame | None, season: str) -> Pick | None:
    """The player to show: the chosen one, else the top row of the All
    players table when it lists the sidebar season (or careers), else the
    season's top scorer among players over the games floor.

    A chosen player follows the sidebar: once it shows another season than
    the one he was chosen at, he moves to it if he played it, and otherwise
    stays at his own season (render_player says so under his name)."""
    player_id = st.session_state.get(PLAYER_ID_KEY)
    if player_id is not None:
        player_id = int(player_id)
        if st.session_state.get(PLAYER_PICKED_AT_KEY) != season:
            st.session_state[PLAYER_PICKED_AT_KEY] = season
            if _played(player_id, season):
                st.session_state[PLAYER_SEASON_KEY] = season
        return Pick(player_id, st.session_state.get(PLAYER_SEASON_KEY) or season, None)
    if default_rows is not None and len(default_rows):
        top = default_rows.iloc[0]
        if "season" not in default_rows:  # Career scope
            return Pick(int(top["player_id"]), str(top["last_season"]), True)
        # A table drawn before the sidebar season changed is stale.
        if top["season"] == season:
            return Pick(int(top["player_id"]), season, False)
    stats = players.player_season_stats(season)
    if stats.empty:
        return None
    pool = stats[stats["gp"] >= qualification_threshold(stats)]
    top = (pool if len(pool) else stats).sort_values("ppg", ascending=False).iloc[0]
    return Pick(int(top["player_id"]), season, False)


def _choose(player_id: int, season: str, sidebar: str) -> None:
    """The scope toggle's on_change: whoever is on screen becomes the chosen
    player, so a default player keeps the scope the reader just picked
    instead of following the table's again on the next run. He is chosen
    at the `sidebar` season, so he still follows it from there (picked_player)."""
    st.session_state[PLAYER_ID_KEY] = player_id
    st.session_state[PLAYER_SEASON_KEY] = season
    st.session_state[PLAYER_PICKED_AT_KEY] = sidebar


def _career_row(player_id: int) -> pd.Series | None:
    career = players.player_career_stats()
    match = career[career["player_id"] == player_id]
    if match.empty:
        return None
    return players.with_career_labels(match).iloc[0]


def render_player(default_rows: pd.DataFrame | None, season: str) -> None:
    """The Player tab at the page's `season`. `default_rows` is the All
    players table as last drawn (or None), whose top row is shown when nobody
    has been chosen."""
    picked = picked_player(default_rows, season)
    if picked is None:
        st.info(f"No player stats for {season} yet.")
        return

    head, toggle = st.columns([4, 1], vertical_alignment="center")
    # Set before the toggle is drawn rather than passed as its default (see
    # lib.widget_state.choice). A default player opens at his table's scope.
    if picked.table_career is not None:
        st.session_state[PLAYER_SCOPE_KEY] = "Career" if picked.table_career else "Season"
    elif st.session_state.get(PLAYER_SCOPE_KEY) not in ("Season", "Career"):
        st.session_state[PLAYER_SCOPE_KEY] = "Season"
    career = (
        toggle.segmented_control(
            "Scope",
            ["Season", "Career"],
            required=True,
            label_visibility="collapsed",
            key=PLAYER_SCOPE_KEY,
            on_change=_choose,
            args=(picked.player_id, picked.season, season),
        )
        == "Career"
    )

    if career:
        row = _career_row(picked.player_id)
    else:
        stats = players.player_season_stats(picked.season)
        match = stats[stats["player_id"] == picked.player_id]
        row = match.iloc[0] if len(match) else None
    if row is None:
        st.info(f"No {'career' if career else picked.season} line for this player.")
        return

    _player_header(row, career, season, picked.season, head)
    if not career and picked.season != season and not _played(picked.player_id, season):
        head.caption(f"{row.player} didn't play {season}; showing {picked.season}.")
    _season_by_season(picked.player_id)
    if career:
        _career_detail(row)
    else:
        _season_detail(row, picked.season)
