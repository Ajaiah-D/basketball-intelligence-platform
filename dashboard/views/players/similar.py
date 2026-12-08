"""The Players page's Similar players tab: the players whose season looks
most like the chosen player's, ranked by lib.similarity.

The player is the Player tab's (player.picked_player), at his season there,
so the two tabs always agree on who and when. His own line is pinned on top
of the list, tinted, so each match reads against him column by column. A
slider sets how many to list, and a click on a row opens that player in the
Player tab.

A switch above the list shows the same ranking four ways (VIEWS): the
Overview (box score and every block's match score), then one view per part
of the profile with the stats behind it and that part's match scores. A
stat the season lacks (play types before 2015-16, tracking before 2013-14,
or too few players with it) is left out of the view, and a caption says so.
"""

from __future__ import annotations

from functools import partial
from typing import Any, NamedTuple

import pandas as pd
import streamlit as st

from core.constants import (
    COMPLETE_BOX_SCORE_FIRST_SEASON,
    DEFENSE_TRACKING_FIRST_SEASON,
    FOULS_DRAWN_FIRST_SEASON,
    HUSTLE_FIRST_SEASON,
    PLAY_TYPES_FIRST_SEASON,
    SHOT_LOCATIONS_FIRST_SEASON,
)
from dashboard.lib import glossary, media, similarity
from dashboard.lib import theme as T
from dashboard.lib.advanced_metrics import PLAYER_COLUMN_CONFIG, minutes_floor
from dashboard.lib.data import advanced
from dashboard.lib.widget_state import choice, selected_position, table_key
from dashboard.views.players.player import picked_player
from dashboard.views.players.search import open_player

# How many players the list holds: the slider's range and starting value.
N_MIN, N_MAX, N_DEFAULT = 5, 25, 10
SIMILAR_N_KEY = "players_similar_n"
# The table's key is this plus the player, season and view
# (similar_table_key), so a selection left on one player's list doesn't
# carry over to the next, and each view draws a grid of its own.
SIMILAR_TABLE_KEY = "players_similar_table"
# The view switch above the list.
SIMILAR_VIEW_KEY = "players_similar_view"
# (player_id, season) for each row of the table as drawn: a click arrives
# as a position, and this turns it into a player.
SIMILAR_ROWS_KEY = "players_similar_rows"
# The tab's widgets, which the page keeps while another tab is open.
KEPT_KEYS = [SIMILAR_N_KEY, SIMILAR_VIEW_KEY]

# The columns the list shows, in order.
COLUMNS = [
    "rank",
    "player_name",
    "team_label",
    "games_played",
    "minutes_per_game",
    "points_per_game",
    "rebounds_per_game",
    "assists_per_game",
    "turnovers_per_game",
    "true_shooting_pct",
    "usage_pct",
    "similarity",
]
# One match score per block of the model, after the overall one.
BLOCK_COLUMNS = [similarity.block_column(b.name) for b in similarity.BLOCKS]


class View(NamedTuple):
    """One way to show the list: the stats after the player's name and team
    (similarity_pool's columns), then the match scores of `blocks`."""

    stats: list[str]
    blocks: list[str]


OVERVIEW = "Overview"
# Who each row is, at the front of every view but the Overview (which has
# its own COLUMNS).
IDENTITY = ["rank", "player_name", "team_label"]
# The switch's views, in its order. The Overview's columns are COLUMNS and
# every block, as before the switch.
VIEWS: dict[str, View] = {
    OVERVIEW: View(
        [c for c in COLUMNS if c not in IDENTITY and c != "similarity"],
        [b.name for b in similarity.BLOCKS],
    ),
    "Scoring style": View(
        [
            "restricted_area_share",
            "mid_range_share",
            "corner_three_share",
            "above_break_three_share",
            "threes_per_36",
            "free_throw_rate",
            "fouls_drawn_per_36",
            "isolation_share",
            "pnr_handler_share",
            "pnr_roll_share",
            "post_up_share",
            "spot_up_share",
        ],
        ["Shot diet", "Play type"],
    ),
    "Defense": View(
        [
            "steal_pct",
            "block_pct",
            "rim_share",
            "contests_per_36",
            "deflections_per_36",
            "fouls_per_36",
            "d_fg_pct_diff",
        ],
        ["Defense"],
    ),
    "Rebounding & creation": View(
        [
            "offensive_rebound_pct",
            "defensive_rebound_pct",
            "height_inches",
            "assist_pct",
            "turnover_pct",
            "screen_assists_per_36",
        ],
        ["Rebounding", "Creation"],
    ),
}

# Columns that are shares (0 to 1) in the pool, printed as percentages
# (31.2) like the Overview's TS% and USG%.
SHARE_COLUMNS = [
    "restricted_area_share",
    "mid_range_share",
    "corner_three_share",
    "above_break_three_share",
    "isolation_share",
    "pnr_handler_share",
    "pnr_roll_share",
    "post_up_share",
    "spot_up_share",
    "rim_share",
]


class Source(NamedTuple):
    """Where a view's stat comes from, and the first season it covers."""

    name: str
    first_season: str


_PLAY_TYPES = Source("Synergy play types", PLAY_TYPES_FIRST_SEASON)
_TRACKING = Source("defender tracking", DEFENSE_TRACKING_FIRST_SEASON)
_HUSTLE = Source("hustle tracking", HUSTLE_FIRST_SEASON)
# The stats a season can lack, by source; any other is in every season the
# tab covers.
SOURCES: dict[str, Source] = {
    **dict.fromkeys(
        [
            "restricted_area_share",
            "mid_range_share",
            "corner_three_share",
            "above_break_three_share",
        ],
        Source("shot locations", SHOT_LOCATIONS_FIRST_SEASON),
    ),
    "fouls_drawn_per_36": Source("fouls drawn", FOULS_DRAWN_FIRST_SEASON),
    **dict.fromkeys(
        [
            "isolation_share",
            "pnr_handler_share",
            "pnr_roll_share",
            "post_up_share",
            "spot_up_share",
        ],
        _PLAY_TYPES,
    ),
    "rim_share": _TRACKING,
    "d_fg_pct_diff": _TRACKING,
    "contests_per_36": _HUSTLE,
    "deflections_per_36": _HUSTLE,
    "screen_assists_per_36": _HUSTLE,
}

# Each view stat's header, and the glossary term behind its hover (None:
# a plain header with no hover).
VIEW_HEADERS: dict[str, tuple[str, str | None]] = {
    "restricted_area_share": ("Rim %", "Rim %"),
    "mid_range_share": ("Mid %", "Mid %"),
    "corner_three_share": ("Corner 3 %", "Corner 3 %"),
    "above_break_three_share": ("Above-break 3 %", "Above-break 3 %"),
    "threes_per_36": ("3PA/36", "3PA/36"),
    "free_throw_rate": ("FT rate", "FT rate (player)"),
    "fouls_drawn_per_36": ("Fouls drawn/36", "Fouls drawn/36"),
    "isolation_share": ("Iso %", "Iso %"),
    "pnr_handler_share": ("PnR handler %", "PnR handler %"),
    "pnr_roll_share": ("Roll man %", "Roll man %"),
    "post_up_share": ("Post-up %", "Post-up %"),
    "spot_up_share": ("Spot-up %", "Spot-up %"),
    "steal_pct": ("STL%", "STL%"),
    "block_pct": ("BLK%", "BLK%"),
    "rim_share": ("Rim share", "Rim share (def)"),
    "contests_per_36": ("Contests/36", "Contested/36"),
    "deflections_per_36": ("Deflections/36", "Deflections/36"),
    "fouls_per_36": ("Fouls/36", "Fouls/36"),
    "d_fg_pct_diff": ("Opp FG% vs normal", "Opp FG% vs normal"),
    "offensive_rebound_pct": ("OREB%", "ORB%"),
    "defensive_rebound_pct": ("DREB%", "DRB%"),
    "height_inches": ("Height", None),
    "assist_pct": ("AST%", "AST%"),
    "turnover_pct": ("TOV%", "TOV%"),
    "screen_assists_per_36": ("Screen ast/36", "Screen assists/36"),
}


# His own line sits on top of the list, tinted with the UI accent, so each
# match reads against him column by column without switching tabs.
REFERENCE_TINT = T.rgba(T.BRAND, 0.16)
# The rank shown on his line, which is not a match.
REFERENCE_RANK = "–"
# Print formats for the styled table: a Styler's display text replaces the
# column config's own format.
_FORMATS = {
    "games_played": "{:.0f}",
    "minutes_per_game": "{:.1f}",
    "points_per_game": "{:.1f}",
    "rebounds_per_game": "{:.1f}",
    "assists_per_game": "{:.1f}",
    "turnovers_per_game": "{:.1f}",
    "true_shooting_pct": "{:.1f}",
    "usage_pct": "{:.1f}",
    "similarity": "{:.0f}",
    **dict.fromkeys(BLOCK_COLUMNS, "{:.0f}"),
    # The views' stats: percentages and rates to one place like the
    # Overview's, FT rate as the ratio the scatter prints.
    **dict.fromkeys(SHARE_COLUMNS, "{:.1f}"),
    **dict.fromkeys(
        [
            "steal_pct",
            "block_pct",
            "offensive_rebound_pct",
            "defensive_rebound_pct",
            "assist_pct",
            "turnover_pct",
            "threes_per_36",
            "fouls_drawn_per_36",
            "contests_per_36",
            "deflections_per_36",
            "fouls_per_36",
            "screen_assists_per_36",
        ],
        "{:.1f}",
    ),
    "free_throw_rate": "{:.3f}",
    "d_fg_pct_diff": "{:+.1f}",
    "height_inches": lambda v: f"{int(v) // 12}'{int(v) % 12}\"",
}


def shown_columns(pool: pd.DataFrame, blocks: list[str]) -> list[str]:
    """COLUMNS that `pool` has, then the match score of each of `blocks` (the
    blocks the ranking used). An older published warehouse has no
    turnovers_per_game; the list then goes without TOV rather than failing.
    A season without tracking defense has no Defense block, and no column
    for it."""
    extra = {"rank", "similarity"}
    used = {similarity.block_column(b) for b in blocks}
    return [c for c in COLUMNS if c in extra or c in pool.columns] + [
        c for c in BLOCK_COLUMNS if c in used
    ]


def similar_table_key(player_id: int, season: str, view: str) -> str:
    """The list's key for one player, season and view."""
    return table_key(f"{SIMILAR_TABLE_KEY}_{player_id}_{season}", view)


class ViewColumns(NamedTuple):
    """view_columns' answer."""

    # The table's columns, in order.
    columns: list[str]
    # The view's stats the season has for no player in the pool.
    missing: list[str]
    # The view's stats some of the pool has, but too few to show.
    sparse: list[str]


def view_columns(view: str, pool: pd.DataFrame, blocks: list[str]) -> ViewColumns:
    """The columns of `view` for a ranking that used `blocks`, against
    `pool` (the qualified players). The Overview is shown_columns. Any other
    view is IDENTITY, then each of its stats at least
    similarity.MIN_COVERAGE of the pool has (what the model asks of a stat
    before it uses it), then its blocks the ranking used. A stat left out is
    `missing` when nobody has it (a season before its source, or a published
    warehouse older than the column) and `sparse` otherwise."""
    if view == OVERVIEW:
        return ViewColumns(shown_columns(pool, blocks), [], [])
    spec = VIEWS[view]
    kept = similarity.usable_features(pool, spec.stats)
    used = set(blocks)
    columns = IDENTITY + kept + [similarity.block_column(b) for b in spec.blocks if b in used]
    out = [c for c in spec.stats if c not in kept]
    missing = [c for c in out if c not in pool.columns or pool[c].isna().all()]
    return ViewColumns(columns, missing, [c for c in out if c not in missing])


def left_out_caption(missing: list[str], sparse: list[str], season: str) -> str:
    """The line that says which of a view's stats are left out for `season`
    and why: a source that starts after the season says when it starts, one
    nobody has a value for otherwise isn't in the data yet, and the rest too
    few players have. Empty when nothing is left out."""
    reasons: dict[str, list[str]] = {}
    year = int(season[:4])
    for col in missing:
        source = SOURCES.get(col)
        if source is not None and year < int(source.first_season[:4]):
            why = f"no {source.name} before {source.first_season}"
        else:
            why = "not in this data yet"
        reasons.setdefault(why, []).append(VIEW_HEADERS[col][0])
    for col in sparse:
        reasons.setdefault(f"too few {season} players have it", []).append(VIEW_HEADERS[col][0])
    if not reasons:
        return ""
    parts = [f"{', '.join(labels)} ({why})" for why, labels in reasons.items()]
    return f"Left out for {season}: {'; '.join(parts)}."


def display_table(table: pd.DataFrame) -> pd.DataFrame:
    """`table` with the shares (SHARE_COLUMNS, 0 to 1) as percentages, the
    way the Overview prints TS% and USG%."""
    shares = [c for c in SHARE_COLUMNS if c in table.columns]
    if not shares:
        return table
    return table.assign(**{c: table[c] * 100 for c in shares})


def with_reference_row(me: pd.Series, ranked: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """The list with his own line pinned on top: a dash for a rank and no
    similarity. Ranks become text so his row can carry the dash."""
    scores = {c: float("nan") for c in ["similarity", *BLOCK_COLUMNS]}
    ref = pd.DataFrame([me]).assign(rank=REFERENCE_RANK, **scores)
    rest = ranked.assign(rank=ranked["rank"].astype(str))
    return pd.concat([ref[columns], rest[columns]], ignore_index=True)


def _style(table: pd.DataFrame):
    """Tint and bold his row (the first) and print the numbers."""

    def highlight(row: pd.Series) -> list[str]:
        css = f"background-color: {REFERENCE_TINT}; font-weight: 700" if row.name == 0 else ""
        return [css] * len(row)

    # Typed loosely: Styler.format wants dict[Any, str | Callable | None].
    formats: dict[Any, Any] = {c: f for c, f in _FORMATS.items() if c in table.columns}
    return table.style.apply(highlight, axis=1).format(formats, na_rep="")


def _view_config() -> dict:
    """Headers for the views' stats: glossary.marked (an ⓘ and its hover)
    for each with a term, a plain header for the rest. No fixed width, so
    each column is as wide as its header and the grid scrolls sideways
    rather than cutting headers short."""
    config = {}
    for col, (label, term) in VIEW_HEADERS.items():
        kwargs = glossary.marked(label, term) if term else {"label": label}
        config[col] = st.column_config.NumberColumn(**kwargs)
    return config


def _column_config() -> dict:
    blocks = {
        similarity.block_column(b.name): st.column_config.NumberColumn(
            b.name,
            help=f"How close the two are on {b.name.lower()} alone: "
            + ", ".join(similarity.FEATURE_LABELS[f] for f in b.features)
            + ". 100 is the same, 0 as different as a typical player",
            format="%.0f",
            width="small",
        )
        for b in similarity.BLOCKS
    }
    return {
        "rank": st.column_config.TextColumn("#", width="small"),
        "player_name": st.column_config.TextColumn("Player", width="medium"),
        "team_label": st.column_config.TextColumn(
            "Team",
            width="small",
            help="Two teams (CHI → BOS) means traded mid-season; the line covers both",
        ),
        "games_played": st.column_config.NumberColumn(**glossary.described("GP")),
        "minutes_per_game": st.column_config.NumberColumn(
            **glossary.described("MIN"), format="%.1f"
        ),
        "points_per_game": st.column_config.NumberColumn("PTS", format="%.1f"),
        "rebounds_per_game": st.column_config.NumberColumn("REB", format="%.1f"),
        "assists_per_game": st.column_config.NumberColumn("AST", format="%.1f"),
        "turnovers_per_game": st.column_config.NumberColumn(
            "TOV", help="Turnovers per game", format="%.1f"
        ),
        "true_shooting_pct": st.column_config.NumberColumn(**glossary.marked("TS%"), format="%.1f"),
        "usage_pct": PLAYER_COLUMN_CONFIG["usage_pct"],
        "similarity": st.column_config.ProgressColumn(
            "Match",
            help="How close the two profiles are, all blocks together: 100 is the "
            "same, 0 as different as a typical player in the pool",
            format="%.0f",
            min_value=0.0,
            max_value=100.0,
            color=T.ACCENT,
            width="medium",
        ),
        **_view_config(),
        **blocks,
    }


def _on_select(key: str) -> None:
    """The table's on_select: open the clicked row's player in the Player
    tab (lib.widget_state.selected_position). A cleared selection opens
    nobody."""
    position = selected_position(key)
    if position is None:
        return
    row = st.session_state[SIMILAR_ROWS_KEY].iloc[position]
    open_player(int(row["player_id"]), str(row["season"]))


def _header(me: pd.Series, season: str) -> None:
    """Whose list this is: avatar, name, team and season."""
    tc = T.team_color(me["team"])
    where = T.chip(f"{me['team_label']} &middot; {season}", tc)
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:12px;margin:.4rem 0 .6rem 0">'
        f"{media.avatar_html(int(me['player_id']), me['player_name'], size=56, ring=tc)}"
        f'<div><span style="font-size:1.25rem;font-weight:800;letter-spacing:-.02em">'
        f"Players most like {me['player_name']}</span><br>"
        f"{where}</div></div>",
        unsafe_allow_html=True,
    )


def method_caption(features: list[str], floor: int, pool_size: int, season: str) -> str:
    """The line under the list that says how it was ranked: the pool, then
    each block used with its weight and stats."""
    used = set(features)
    parts = []
    for b in similarity.BLOCKS:
        mine = [similarity.FEATURE_LABELS[f] for f in b.features if f in used]
        if mine:
            parts.append(f"{b.name} (weight {b.weight:g}: {', '.join(mine)})")
    missing = [b.name for b in similarity.BLOCKS if not any(f in used for f in b.features)]
    gap = f" {season} has no data for {', '.join(missing)}." if missing else ""
    shrunk = (
        " Play-type shares from a small sample are pulled toward those players' average."
        if used & set(similarity.PLAY_TYPE_FEATURES)
        else ""
    )
    return (
        f"Matched on how he plays, not how well. Compared with the {pool_size} players "
        f"who played {floor}+ minutes in {season}, in blocks: {'; '.join(parts)}.{gap} "
        f"Each stat is a z-score over those players (capped at ±{similarity.Z_CAP:g}), "
        "each block counts by its weight however many stats it has, and players are "
        f"ranked by how far apart their profiles are.{shrunk} Role weighs least, so stars "
        "aren't matched just for being stars. Positions play no part; height a small "
        "one. Click a row to open that player."
    )


def render_similar(default_rows: pd.DataFrame | None, season: str) -> None:
    """The Similar players tab at the page's `season`. `default_rows` is the
    All players table as last drawn, as for the Player tab."""
    picked = picked_player(default_rows, season)
    if picked is None:
        st.info(f"No player stats for {season} yet.")
        return
    at = picked.season
    if not advanced.marts_available():
        st.caption("Similar players needs advanced stats, which this warehouse doesn't have yet.")
        return
    if at not in advanced.advanced_seasons():
        st.caption(
            f"No similar players for {at}: the comparison uses advanced stats, which "
            f"start in {COMPLETE_BOX_SCORE_FIRST_SEASON}, the first season with complete "
            "box scores."
        )
        return
    pool = advanced.similarity_pool(at)
    mine = pool[pool["player_id"] == picked.player_id]
    if mine.empty:
        st.info(f"No {at} line for this player.")
        return
    me = mine.iloc[0]
    _header(me, at)

    floor = minutes_floor(pool)
    if me["minutes"] < floor:
        st.caption(
            f"{me['player_name']} played {int(me['minutes'])} minutes in {at}, under the "
            f"{floor}-minute floor: too few to compare."
        )
        return

    st.session_state.setdefault(SIMILAR_N_KEY, N_DEFAULT)
    view = choice(SIMILAR_VIEW_KEY, list(VIEWS))
    slider, switch = st.columns([2, 3])
    n = slider.slider("Players to show", N_MIN, N_MAX, key=SIMILAR_N_KEY)
    # required: a click on the chosen view keeps it rather than clearing it.
    switch.segmented_control(
        "View",
        list(VIEWS),
        required=True,
        key=SIMILAR_VIEW_KEY,
        help="The same list, with the stats behind one part of the match",
    )
    result = similarity.rank_similar(pool, picked.player_id, floor, n)
    ranked = result.ranked

    shown = view_columns(view, similarity.qualified(pool, floor), result.blocks)
    table = display_table(with_reference_row(me, ranked, shown.columns))
    # His row is first, so a click on it opens him: the same as any row.
    ids = pd.concat([pd.Series([me["player_id"]]), ranked["player_id"]], ignore_index=True)

    st.session_state[SIMILAR_ROWS_KEY] = pd.DataFrame({"player_id": ids, "season": at})
    key = similar_table_key(picked.player_id, at, view)
    st.dataframe(
        _style(table),
        hide_index=True,
        height=(len(table) + 1) * 38 + 3,
        row_height=38,
        column_config=_column_config(),
        on_select=partial(_on_select, key),
        # Cell selection too, so a click anywhere on the row opens him.
        selection_mode=["single-row", "single-cell"],
        key=key,
    )
    gaps = left_out_caption(shown.missing, shown.sparse, at)
    if gaps:
        st.caption(gaps)
    st.caption(method_caption(result.features, floor, result.pool_size, at))
