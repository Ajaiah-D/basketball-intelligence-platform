"""The Players page's Compare tab: two player-seasons head to head, from any
era. A radar of eight percentiles (each player ranked among the qualified
players of his own season, so a 1996 season and a 2026 season sit on the
same footing) and the per-game line side by side.

Overview is those two. Scoring, Advanced and Defense swap them for that
group's stats as paired percentile bars, with each raw number printed beside
its bar, ranked the way the Player tab ranks them: among the season's players
over the minutes floor.

The tab shows numbers and never calls a winner. Each side is one searchable
box of every player in the warehouse (named with his career span) and,
beside it, a box of that player's seasons. With nobody chosen the tab opens on the
sidebar season's top two scorers.

Side A is the page's player. It opens on the player the Player tab shows,
at his season there, and follows him when another tab or the search picks
someone new; picking a player or a season on side A makes that the page's
player (search.choose_player) without leaving the tab. Side B is the reader's
own: it opens on the season's top scorer who isn't side A and keeps its
pick while another tab is open.
"""

import html
from typing import NamedTuple

import pandas as pd
import streamlit as st

from core.constants import ON_OFF_FIRST_SEASON
from core.fmt import ordinal
from dashboard.lib import glossary, viz, viz_compare
from dashboard.lib import state as shared_state
from dashboard.lib import theme as T
from dashboard.lib.advanced_metrics import minutes_floor
from dashboard.lib.data import diagnosis, seasons
from dashboard.lib.defense_metrics import FOULS_ROLE_NOTE, ON_OFF_THRESHOLD_NOTE
from dashboard.lib.stats import percentile_of
from dashboard.lib.widget_state import choice
from dashboard.views.players.player import picked_player
from dashboard.views.players.scatter import LOWER_IS_BETTER, METRICS, format_value
from dashboard.views.players.search import PLAYER_ID_KEY, career_labels, choose_player

# Each side's player box (a player_id) and season box.
A_KEY = "players_compare_a"
B_KEY = "players_compare_b"
A_SEASON_KEY = "players_compare_a_season"
B_SEASON_KEY = "players_compare_b_season"
# The page's player as side A last took him or gave him, (season,
# player_id). A different page's player on a later run means another tab or
# the search chose him, and side A moves to him; side A's own pick is stored
# here as it is made, so it never reads as such a change.
A_SYNCED_KEY = "players_compare_a_synced"
# Side B's boxes, which the page keeps as they were while another tab is
# open (table.keep_filters). Side A's aren't kept: it follows the page's
# player instead.
VIEW_KEY = "players_compare_view"
KEPT_KEYS = [B_KEY, B_SEASON_KEY, VIEW_KEY]
# Fewer spokes than this is a line or a wedge, not a shape to compare.
MIN_SPOKES = 3

NOT_QUALIFIED = "not enough games for percentiles"
METHOD = (
    "Percentiles rank each player among the qualified players of his own season, "
    "so players from different eras compare on the same footing."
)


class RadarAxis(NamedTuple):
    """One spoke: its plain name, the mart column holding the stat it ranks
    (its percentile is `<column>_pctile`) and the stat's label and glossary
    term."""

    name: str
    column: str
    label: str
    term: str


# In the radar's order, clockwise from the top.
RADAR_AXES = (
    RadarAxis("Scoring", "points_per_game", "PTS", "PTS"),
    RadarAxis("Efficiency", "true_shooting_pct", "TS%", "TS%"),
    RadarAxis("Rebounding", "rebound_pct", "REB%", "REB%"),
    RadarAxis("Playmaking", "assist_pct", "AST%", "AST%"),
    RadarAxis("Ball security", "turnover_pct", "TOV%", "TOV%"),
    RadarAxis("Steals", "steal_pct", "STL%", "STL%"),
    RadarAxis("Blocks", "block_pct", "BLK%", "BLK%"),
    RadarAxis("3-pt volume", "threes_made_per_game", "3PM", "3PM"),
)

# The per-game line: label and column (all keys of scatter.METRICS, which
# gives each one's glossary term and print format).
STAT_LINE = (
    ("PTS", "points_per_game"),
    ("REB", "rebounds_per_game"),
    ("AST", "assists_per_game"),
    ("STL", "steals_per_game"),
    ("BLK", "blocks_per_game"),
    ("3PM", "threes_made_per_game"),
    ("TS%", "true_shooting_pct"),
    ("MIN", "minutes_per_game"),
)


OVERVIEW = "Overview"
# The other views: each is a set of scatter.METRICS keys, in row order.
STAT_GROUPS: dict[str, tuple[str, ...]] = {
    "Scoring": (
        "points_per_game",
        "true_shooting_pct",
        "effective_fg_pct",
        "threes_made_per_game",
        "three_point_attempt_rate",
        "free_throw_rate",
        "fouls_drawn_per_36",
        "usage_pct",
    ),
    "Advanced": (
        "assist_pct",
        "turnover_pct",
        "rebound_pct",
        "usage_pct",
        "game_score",
        "player_impact_estimate",
        "plus_minus",
        "minutes_per_game",
    ),
    "Defense": (
        "on_court_def_rating",
        "def_on_minus_off",
        "d_fg_pct_diff",
        "rim_fg_pct",
        "contested_per_36",
        "deflections_per_36",
        "steal_pct",
        "block_pct",
        "charges_per_36",
        "loose_balls_per_36",
        "box_outs_per_36",
        "fouls_per_36",
    ),
}
VIEWS = (OVERVIEW, *STAT_GROUPS)
# Ranked by how much, which says nothing about how well.
VOLUME_STATS = (
    "three_point_attempt_rate",
    "usage_pct",
    "minutes_per_game",
)


class Ranked(NamedTuple):
    """One player-season's stats for a view: each column's value and its
    percentile (both None when he has no value, the percentile alone None
    when he is under the season's minutes floor), and that floor."""

    values: dict[str, float | None]
    percentiles: dict[str, float | None]
    floor: int
    under_floor: bool


def ranked_stats(season: str, player_id: int, columns: tuple[str, ...]) -> Ranked:
    """`columns` for one player-season, ranked among that season's players
    over the minutes floor: the Player tab's pool, so the two tabs agree."""
    rows = diagnosis.league_player_rows(season, 1)
    floor = minutes_floor(rows)
    pool = rows[rows["minutes"] >= floor]
    mine = rows[rows["player_id"] == player_id]
    me = mine.iloc[0] if len(mine) else None
    under = me is None or me["minutes"] < floor
    values: dict[str, float | None] = {}
    percentiles: dict[str, float | None] = {}
    for column in columns:
        value = None if me is None or pd.isna(me[column]) else float(me[column])
        values[column] = value
        percentiles[column] = (
            None
            if value is None or under
            else percentile_of(pool[column], value, column not in LOWER_IS_BETTER)
        )
    return Ranked(values, percentiles, floor, under)


def available_axes(rows: list[pd.Series]) -> tuple[list[RadarAxis], dict[str, list[str]]]:
    """The spokes every one of `rows` has a percentile for, and the names of
    those it lacks by season ({"1984-85": ["Rebounding", ...]}). A spoke
    either side lacks is dropped for both, so the two outlines are drawn on
    the same axes."""
    kept = [axis for axis in RADAR_AXES if all(pd.notna(r[f"{axis.column}_pctile"]) for r in rows)]
    dropped: dict[str, list[str]] = {}
    for row in rows:
        for axis in RADAR_AXES:
            if pd.isna(row[f"{axis.column}_pctile"]):
                names = dropped.setdefault(row["season"], [])
                if axis.name not in names:
                    names.append(axis.name)
    return kept, dropped


# Side A and side B: the first two series slots (blue, orange), the same pair
# for every compare. The colour follows the side, never the team: team
# colours are identity accents for UI chrome, and as series they collide.
# About a quarter of the current teams' pairs sit under the normal-vision
# floor of 15 (LAL and CLE gold are 0.5 apart, CHI and ATL red 1.1), so
# LeBron's Miami season against his Lakers season drew two golds, and a
# Mavericks player against himself drew the team's blue against the accent
# blue (2.4 apart). This pair passes the dataviz validator on SURFACE in
# dark mode: normal-vision distance 31.8, worst colour-blind distance 26.8
# (protan), both above 3:1 contrast. The legend and each side's header name
# the player and season, so colour is never the only key.
SIDE_COLORS = (T.SERIES[0], T.SERIES[1])


def _sidebar() -> str:
    return st.session_state.get(shared_state.SEASON_KEY) or seasons.seasons()[0]


def scope_pick() -> tuple[str, int] | None:
    """(season, player_id) of the player open in the Player tab, at his
    season there; None when nobody has been chosen (the Player tab then
    shows a default, which the Compare tab doesn't follow)."""
    if st.session_state.get(PLAYER_ID_KEY) is None:
        return None
    picked = picked_player(None, _sidebar())
    return None if picked is None else (picked.season, picked.player_id)


def default_season(player_id: int, sidebar_season: str) -> str | None:
    """The season a side opens on for `player_id`: the sidebar's if he
    played it, else his latest; None when the compare data has none."""
    played = diagnosis.compare_seasons(player_id)
    if not played:
        return None
    return sidebar_season if sidebar_season in played else played[0]


def _share(season: str, player_id: int) -> None:
    """Make side A's player-season the page's player, at Season scope, and
    note it as in step, so side A doesn't take it as someone else's pick."""
    choose_player(player_id, season)
    st.session_state[A_SYNCED_KEY] = (season, player_id)


def _on_player(key: str, season_key: str) -> None:
    """A player box's on_change: his season box goes back to his default
    season, and on side A the pick becomes the page's player. Callbacks run
    before the widgets are drawn again, so writing the season box's key is
    allowed here."""
    player_id = st.session_state.get(key)
    if player_id is None:
        return
    season = default_season(int(player_id), _sidebar())
    if season is None:
        st.session_state.pop(season_key, None)
        return
    st.session_state[season_key] = season
    if key == A_KEY:
        _share(season, int(player_id))


def _on_a_season() -> None:
    """Side A's season box's on_change: that season becomes the page's."""
    player_id = st.session_state.get(A_KEY)
    season = st.session_state.get(A_SEASON_KEY)
    if player_id is not None and season is not None:
        _share(str(season), int(player_id))


def _defaults(sidebar_season: str, scope: tuple[str, int] | None) -> dict[str, tuple[str, int]]:
    """Where each side opens, as (season, player_id): A on the scope player,
    else the season's top scorer; B on the season's top scorer who isn't A.
    A side is missing when the season has no qualified scorer to open on."""
    top = [int(pid) for pid in diagnosis.top_scorers(sidebar_season, 2)["player_id"]]
    opened: dict[str, tuple[str, int]] = {}
    if scope is not None:
        opened["A"] = scope
    elif top:
        opened["A"] = (sidebar_season, top[0])
    a_id = opened["A"][1] if "A" in opened else None
    b_id = next((pid for pid in top if pid != a_id), top[0] if top else None)
    if b_id is not None:
        opened["B"] = (sidebar_season, b_id)
    return opened


def _follow_scope(scope: tuple[str, int] | None) -> None:
    """Move side A to the page's player when something else chose him since
    side A last took or gave him, so a box value left from an earlier visit
    never wins over a newer pick. Runs before side A is drawn, so the writes
    are allowed and reach the browser with the boxes."""
    if scope is None or scope == st.session_state.get(A_SYNCED_KEY):
        return
    st.session_state[A_SYNCED_KEY] = scope
    st.session_state[A_KEY] = scope[1]
    st.session_state[A_SEASON_KEY] = scope[0]


def _picker(
    side: str,
    key: str,
    season_key: str,
    labels: dict[int, str],
    sidebar_season: str,
    opened: tuple[str, int] | None,
) -> tuple[str, int] | None:
    """One side: a searchable box of every player and, beside it, a narrow
    box of his seasons, newest first. `opened` is where the side starts
    while it holds no player. Returns (season, player_id), or None when the
    side has no player-season to show.

    Both boxes take their value from session state, set here before they
    are drawn and never passed as a default (index stays 0, or None when
    there is nobody to open on), so Streamlit has no default to warn about
    alongside it."""
    if st.session_state.get(key) not in labels:
        st.session_state.pop(key, None)
        if opened is not None:
            st.session_state[key] = opened[1]
            st.session_state[season_key] = opened[0]
    name_col, season_col = st.columns([3, 1], vertical_alignment="bottom")
    with name_col:
        player_id = st.selectbox(
            f"Player {side}",
            list(labels),
            index=0 if key in st.session_state else None,
            format_func=labels.__getitem__,
            placeholder="Search any player",
            # Substring, as the page search matches (search.render_search).
            filter_mode="contains",
            key=key,
            on_change=_on_player,
            args=(key, season_key),
        )
    if player_id is None:
        return None
    played = diagnosis.compare_seasons(int(player_id))
    if not played:
        season_col.caption("No seasons to compare")
        return None
    # A season he has no line in (the page's player at a season the compare
    # data lacks, or a value left from another player) goes to his default.
    if st.session_state.get(season_key) not in played:
        st.session_state[season_key] = default_season(int(player_id), sidebar_season)
    with season_col:
        season = st.selectbox(
            "Season",
            played,
            key=season_key,
            on_change=_on_a_season if side == "A" else None,
        )
    return str(season), int(player_id)


def _who(row: pd.Series, color: str) -> str:
    """The side's name, season, team and games, in its colour, with the note
    when it has no percentiles."""
    swatch = (
        f'<span style="display:inline-block;width:10px;height:10px;background:{color};'
        f'margin-right:8px"></span>'
    )
    line = (
        f"{swatch}<b>{html.escape(row['player'])}</b> "
        f'<span style="color:{T.MUTED}">{row["season"]} · {html.escape(row["team_label"])}'
        f" · {int(row['games_played'])} GP</span>"
    )
    if not row["is_qualified"]:
        line += f'<br><span style="color:{T.MUTED}">{NOT_QUALIFIED}</span>'
    return line


def _section(title: str, help: str = "") -> None:
    st.markdown(f"#### {title}{T.tip(help) if help else ''}", unsafe_allow_html=True)


def _key_row(items: list[tuple[str, str]]) -> None:
    """Names with a hover each, for the labels a chart can't hold a tip on."""
    cells = "".join(f"<span>{label}{T.tip(text)}</span>" for label, text in items)
    st.markdown(
        f'<div style="display:flex;flex-wrap:wrap;gap:4px 16px;color:{T.MUTED};'
        f'font-size:0.85rem">{cells}</div>',
        unsafe_allow_html=True,
    )


def _name(row: pd.Series) -> str:
    return f"{row['player']} {row['season']}"


def _radar(rows: list[pd.Series], colors: list[str]) -> None:
    """The percentile radar, or the one line saying why there isn't one."""
    _section("Where each ranks", glossary.TERMS["Player percentile"])
    ranked = [(r, c) for r, c in zip(rows, colors, strict=True) if r["is_qualified"]]
    if not ranked:
        st.info("Neither player-season has enough games for percentiles, so there is no radar.")
        return
    axes, dropped = available_axes([r for r, _ in ranked])
    gone = "; for ".join(f"{season}: {', '.join(names)}" for season, names in dropped.items())
    if len(axes) < MIN_SPOKES:
        st.info(
            f"Too few percentiles exist for a radar (not available for {gone}). "
            "The stat line still compares them."
        )
        return
    sides = []
    for row, color in ranked:
        values, hovers = [], []
        for axis in axes:
            pct = float(row[f"{axis.column}_pctile"])
            values.append(pct)
            hovers.append(
                f"{axis.label} {format_value(axis.column, float(row[axis.column]))}"
                f" · {ordinal(round(pct))} percentile"
            )
        sides.append(viz_compare.RadarSide(_name(row), color, values, hovers))
    fig = viz_compare.compare_radar([a.name for a in axes], sides)
    st.plotly_chart(fig, config=viz.PLOTLY_CONFIG, width="stretch")
    st.caption(METHOD)
    if dropped:
        st.caption(f"Not available for {gone}.")
    _key_row([(f"{a.name} ({a.label})", glossary.TERMS[a.term]) for a in axes])


def _stat_line(rows: list[pd.Series], colors: list[str]) -> None:
    """The per-game line, side by side."""
    _section("Per game")
    stats = []
    for label, column in STAT_LINE:
        values = [None if pd.isna(r[column]) else float(r[column]) for r in rows]
        texts = ["-" if v is None else format_value(column, v) for v in values]
        stats.append(viz_compare.BarStat(label, values, texts))
    sides = [viz_compare.BarSide(_name(r), c) for r, c in zip(rows, colors, strict=True)]
    fig = viz_compare.compare_bars(stats, sides)
    st.plotly_chart(fig, config=viz.PLOTLY_CONFIG, width="stretch")
    _key_row([(label, glossary.TERMS[METRICS[column].term]) for label, column in STAT_LINE])


def _bar_text(column: str, side: Ranked) -> str:
    value, pct = side.values[column], side.percentiles[column]
    if value is None:
        return "-"
    shown = format_value(column, value)
    return shown if pct is None else f"{shown} · {ordinal(round(pct))}"


def _labels(columns: list[str]) -> str:
    return ", ".join(METRICS[c].label for c in columns)


def _group(view: str, rows: list[pd.Series], colors: list[str]) -> None:
    """One of STAT_GROUPS as paired percentile bars, in two columns. A stat
    neither side has is left out and named below; one only one side has
    stays, with a dash for the other."""
    _section(view)
    columns = STAT_GROUPS[view]
    ranked = [ranked_stats(str(r["season"]), int(r["player_id"]), columns) for r in rows]
    shown = [c for c in columns if any(side.values[c] is not None for side in ranked)]
    if not shown:
        st.info(f"No {view.lower()} stats exist for either of these seasons.")
        return
    sides = [viz_compare.BarSide(_name(r), c) for r, c in zip(rows, colors, strict=True)]
    half = (len(shown) + 1) // 2
    for box, part in zip(st.columns(2), (shown[:half], shown[half:]), strict=True):
        if not part:
            continue
        stats = [
            viz_compare.BarStat(
                METRICS[c].label,
                [side.percentiles[c] for side in ranked],
                [_bar_text(c, side) for side in ranked],
            )
            for c in part
        ]
        fig = viz_compare.compare_bars(stats, sides, full=100)
        # The names above the views are the key; a legend per column would
        # wrap differently in each and push their rows out of line.
        fig.update_layout(showlegend=False, margin_t=4)
        box.plotly_chart(fig, config=viz.PLOTLY_CONFIG, width="stretch")

    floors = {str(r["season"]): side.floor for r, side in zip(rows, ranked, strict=True)}
    who = ", ".join(f"{floor}+ minutes in {season}" for season, floor in floors.items())
    notes = [
        "Each bar is a percentile, so longer always ranks higher; the text is the stat, "
        f"then the percentile. Ranked among players with {who}."
    ]
    flipped = [c for c in shown if c in LOWER_IS_BETTER]
    if flipped:
        notes.append(f"Flipped, since lower is better: {_labels(flipped)}.")
    volume = [c for c in shown if c in VOLUME_STATS]
    if volume:
        notes.append(f"For {_labels(volume)}, longer means more, not better.")
    if "fouls_per_36" in shown:
        notes.append(FOULS_ROLE_NOTE)
    for row, side in zip(rows, ranked, strict=True):
        if side.under_floor:
            notes.append(f"{_name(row)} is under the minutes floor, so his stats aren't ranked.")
        missing = [c for c in columns if side.values[c] is None]
        if missing:
            notes.append(f"Not available for {_name(row)}: {_labels(missing)}.")
        if "def_on_minus_off" in missing and str(row["season"]) >= ON_OFF_FIRST_SEASON:
            notes.append(ON_OFF_THRESHOLD_NOTE)
    st.caption(" ".join(dict.fromkeys(notes)))
    _key_row([(METRICS[c].label, glossary.TERMS[METRICS[c].term]) for c in shown])


def render_compare() -> None:
    """The Compare tab."""
    if not diagnosis.percentiles_available():
        st.info("The player compare arrives with the next data refresh.")
        return
    sidebar = _sidebar()
    scope = scope_pick()
    _follow_scope(scope)
    opened = _defaults(sidebar, scope)
    labels = career_labels()
    left, right = st.columns(2)
    with left:
        a_pick = _picker("A", A_KEY, A_SEASON_KEY, labels, sidebar, opened.get("A"))
        a_head = st.container()
    with right:
        b_pick = _picker("B", B_KEY, B_SEASON_KEY, labels, sidebar, opened.get("B"))
        b_head = st.container()
    if a_pick is None or b_pick is None:
        st.info("Pick a player-season on each side to compare them.")
        return

    a_row, b_row = (diagnosis.compare_line(*pick) for pick in (a_pick, b_pick))
    if a_row is None or b_row is None:
        st.info("One of those player-seasons is not in the warehouse. Pick another.")
        return
    rows = [a_row, b_row]
    colors = list(SIDE_COLORS)
    a_head.markdown(_who(a_row, colors[0]), unsafe_allow_html=True)
    b_head.markdown(_who(b_row, colors[1]), unsafe_allow_html=True)
    if a_pick == b_pick:
        st.caption("Both sides are the same player-season. Pick another to compare.")

    view = choice(VIEW_KEY, VIEWS)
    # required: a click on the chosen view keeps it rather than clearing it.
    st.segmented_control(
        "Stats to compare",
        VIEWS,
        required=True,
        key=VIEW_KEY,
        label_visibility="collapsed",
    )
    if view != OVERVIEW:
        _group(view, rows, colors)
        return

    radar, line = st.columns(2)
    with radar:
        _radar(rows, colors)
    with line:
        _stat_line(rows, colors)
