"""The Players page's Similar players tab (dashboard/views/players/similar.py),
rendered with AppTest against the real warehouse. The ranking itself is
tested on synthetic pools in test_similarity.py."""

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard.lib import glossary, similarity
from dashboard.lib.advanced_metrics import minutes_floor
from dashboard.lib.data import advanced, seasons
from dashboard.lib.state import PLAYERS_PICK_KEY
from dashboard.views.players import similar

SCRIPT = """
import streamlit as st
from dashboard.lib.data import seasons
from dashboard.views import players
with st.sidebar:
    st.selectbox("Season", seasons.seasons(), key="season")
players.render()
"""


def _season() -> str:
    """The newest season with advanced stats."""
    return next(s for s in seasons.seasons() if s in advanced.advanced_seasons())


def _unique(pool: pd.DataFrame) -> pd.DataFrame:
    """`pool` less any player whose name another player in the warehouse
    shares, so a preset by name opens the right one."""
    return pool[~pool["player_name"].duplicated(keep=False)]


def _app(season: str, name: str) -> AppTest:
    """The page on the Similar players tab, with `name` preset at `season`."""
    at = AppTest.from_string(SCRIPT, default_timeout=60)
    at.session_state["season"] = season
    at.session_state[PLAYERS_PICK_KEY] = name
    at.run()
    assert not at.exception, at.exception
    at.session_state["players_tab__next"] = "Similar players"
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["players_tab"] == "Similar players"
    return at


def _qualified_player(con, season: str | None = None) -> tuple[str, int, str]:
    """(season, player_id, name) of the season's minutes leader (the
    newest season with advanced stats unless given)."""
    season = season or _season()
    pool = advanced.player_advanced(season)
    top = _unique(pool).sort_values("minutes", ascending=False).iloc[0]
    return season, int(top["player_id"]), str(top["player_name"])


def _table(at: AppTest, player_id: int, season: str, view: str = similar.OVERVIEW) -> pd.DataFrame:
    """The table as drawn in `view`: his own line first, then the matches."""
    return at.dataframe(key=similar.similar_table_key(player_id, season, view)).value


def _matches(
    at: AppTest, player_id: int, season: str, view: str = similar.OVERVIEW
) -> pd.DataFrame:
    """The table's matches, without his own line on top."""
    return _table(at, player_id, season, view).iloc[1:].reset_index(drop=True)


def _show(at: AppTest, view: str) -> None:
    """Pick `view` on the switch above the list."""
    at.button_group(key=similar.SIMILAR_VIEW_KEY).set_value(view).run()
    assert not at.exception, at.exception


def _captions(at: AppTest) -> str:
    return " ".join(c.value for c in at.caption)


def test_the_list_ranks_others_and_says_how(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    table = _table(at, player_id, season)
    assert list(table.columns) == similar.COLUMNS + similar.BLOCK_COLUMNS
    # His own line on top, for reference: no rank, no similarity.
    me = table.iloc[0]
    assert me["player_name"] == name
    assert me["rank"] == similar.REFERENCE_RANK
    assert pd.isna(me["similarity"])
    shown = _matches(at, player_id, season)
    assert len(shown) == similar.N_DEFAULT
    assert list(shown["rank"]) == [str(i) for i in range(1, similar.N_DEFAULT + 1)]
    assert name not in set(shown["player_name"])
    assert shown["similarity"].is_monotonic_decreasing
    assert shown["similarity"].between(0, 100).all()
    for column in similar.BLOCK_COLUMNS:
        assert pd.isna(me[column])
        assert shown[column].between(0, 100).all()
    # The same ranking the module gives.
    pool = advanced.similarity_pool(season)
    expected = similarity.rank_similar(pool, player_id, minutes_floor(pool), similar.N_DEFAULT)
    assert list(shown["player_name"]) == list(expected.ranked["player_name"])
    floor = minutes_floor(pool)
    caption = _captions(at)
    assert f"{floor}+ minutes" in caption and "z-score" in caption
    assert "how he plays, not how well" in caption
    for block in similarity.BLOCKS:
        assert f"{block.name} (weight {block.weight:g}" in caption
    assert all(label in caption for label in similarity.FEATURE_LABELS.values())
    assert f"Players most like {name}" in " ".join(m.value for m in at.markdown)


def test_the_slider_sets_how_many_are_listed(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    slider = at.slider(key=similar.SIMILAR_N_KEY)
    assert (slider.min, slider.max, slider.value) == (similar.N_MIN, similar.N_MAX, 10)
    for n in (5, 25):
        at.slider(key=similar.SIMILAR_N_KEY).set_value(n).run()
        assert not at.exception, at.exception
        assert len(_matches(at, player_id, season)) == n
    # The five are the top five of the 25.
    at.slider(key=similar.SIMILAR_N_KEY).set_value(5).run()
    five = list(_matches(at, player_id, season)["player_name"])
    at.slider(key=similar.SIMILAR_N_KEY).set_value(25).run()
    assert list(_matches(at, player_id, season)["player_name"])[:5] == five


def test_the_list_size_survives_a_visit_to_another_tab(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    at.slider(key=similar.SIMILAR_N_KEY).set_value(15).run()
    at.session_state["players_tab__next"] = "Player"
    at.run()
    at.session_state["players_tab__next"] = "Similar players"
    at.run()
    assert not at.exception, at.exception
    assert at.slider(key=similar.SIMILAR_N_KEY).value == 15
    assert len(_matches(at, player_id, season)) == 15


def test_a_player_under_the_minutes_floor_gets_no_list(con):
    season = _season()
    pool = advanced.player_advanced(season)
    floor = minutes_floor(pool)
    under = _unique(pool[(pool["minutes"] < floor) & (pool["minutes"] > 0)])
    if under.empty:
        pytest.skip("nobody under the floor")
    name = str(under.sort_values("minutes").iloc[0]["player_name"])
    at = _app(season, name)
    assert "too few to compare" in _captions(at)
    assert not at.dataframe


def test_a_season_before_complete_box_scores_gets_no_list(con):
    old = seasons.seasons()[-1]
    if old in advanced.advanced_seasons():
        pytest.skip("the warehouse's oldest season has advanced stats")
    row = con.execute(
        """
        select player_name from main_marts.mart_player_season
        where season = ? and games_played >= 25 and player_name in (
            select player_name from main_marts.mart_player_season
            group by player_name having count(distinct player_id) = 1
        )
        order by points_per_game desc limit 1
        """,
        [old],
    ).fetchone()
    at = _app(old, row[0])
    assert "start in" in _captions(at)
    assert not at.dataframe


def test_selecting_a_row_opens_that_player(monkeypatch):
    # Row clicks can't be made through AppTest; this is the table's
    # on_select, fed the selection Streamlit would hand it.
    rows = pd.DataFrame({"player_id": [11, 22], "season": "2024-25"})
    key = "players_similar_table_1_2024-25"
    monkeypatch.setattr(
        st, "session_state", {key: {"selection": {"rows": [1]}}, similar.SIMILAR_ROWS_KEY: rows}
    )
    opened = []
    monkeypatch.setattr(similar, "open_player", lambda *a, **k: opened.append(a))
    similar._on_select(key)
    assert opened == [(22, "2024-25")]
    st.session_state[key] = {"selection": {"rows": [], "cells": [(0, "player_name")]}}
    similar._on_select(key)
    assert opened[-1] == (11, "2024-25")
    st.session_state[key] = {"selection": {"rows": [], "cells": []}}
    similar._on_select(key)
    assert len(opened) == 2


def _ranked() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "rank": [1, 2],
            "player_id": [22, 33],
            "player_name": ["B", "C"],
            "similarity": [0.8, 0.6],
            "points_per_game": [20.0, 15.0],
        }
    )


def test_his_line_is_pinned_above_the_matches():
    me = pd.Series({"player_id": 11, "player_name": "A", "points_per_game": 18.0})
    columns = ["rank", "player_name", "points_per_game", "similarity"]
    table = similar.with_reference_row(me, _ranked(), columns)
    assert list(table["player_name"]) == ["A", "B", "C"]
    assert list(table["rank"]) == [similar.REFERENCE_RANK, "1", "2"]
    assert pd.isna(table["similarity"].iloc[0])
    assert list(table["points_per_game"]) == [18.0, 20.0, 15.0]


def test_an_older_warehouse_without_turnovers_drops_tov_instead_of_failing():
    with_tov = pd.DataFrame(columns=[c for c in similar.COLUMNS if c not in ("rank", "similarity")])
    assert similar.shown_columns(with_tov, []) == similar.COLUMNS
    without = with_tov.drop(columns=["turnovers_per_game"])
    assert similar.shown_columns(without, []) == [
        c for c in similar.COLUMNS if c != "turnovers_per_game"
    ]


def test_only_the_blocks_the_ranking_used_get_a_column():
    pool = pd.DataFrame(columns=[c for c in similar.COLUMNS if c not in ("rank", "similarity")])
    every = [b.name for b in similarity.BLOCKS]
    assert similar.shown_columns(pool, every) == similar.COLUMNS + similar.BLOCK_COLUMNS
    # A season before tracking defense has no Defense block.
    no_defense = [b for b in every if b != "Defense"]
    assert similarity.block_column("Defense") not in similar.shown_columns(pool, no_defense)


def test_the_caption_names_a_block_the_season_lacks():
    used = [f for b in similarity.BLOCKS if b.name != "Defense" for f in b.features]
    caption = similar.method_caption(used, 500, 300, "2005-06")
    assert "2005-06 has no data for Defense." in caption
    assert "Defense (weight" not in caption


def test_the_play_type_block_gets_its_own_column():
    assert similarity.block_column("Shot diet") in similar.BLOCK_COLUMNS
    assert "play_type_match" in similar.BLOCK_COLUMNS


def test_the_caption_says_small_play_type_samples_are_shrunk_only_when_used():
    every = [f for b in similarity.BLOCKS for f in b.features]
    assert "pulled toward" in similar.method_caption(every, 500, 300, "2025-26")
    before = [f for f in every if f not in similarity.PLAY_TYPE_FEATURES]
    caption = similar.method_caption(before, 500, 300, "2010-11")
    assert "pulled toward" not in caption
    assert "2010-11 has no data for Play type." in caption


# --- The views: the same list, the stats behind one part of the match ------------


def test_the_views_and_their_columns():
    assert list(similar.VIEWS) == [
        "Overview",
        "Scoring style",
        "Defense",
        "Rebounding & creation",
    ]
    assert similar.VIEWS["Scoring style"].stats == [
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
    ]
    assert similar.VIEWS["Scoring style"].blocks == ["Shot diet", "Play type"]
    assert similar.VIEWS["Defense"].stats == [
        "steal_pct",
        "block_pct",
        "rim_share",
        "contests_per_36",
        "deflections_per_36",
        "fouls_per_36",
        "d_fg_pct_diff",
    ]
    assert similar.VIEWS["Defense"].blocks == ["Defense"]
    assert similar.VIEWS["Rebounding & creation"].stats == [
        "offensive_rebound_pct",
        "defensive_rebound_pct",
        "height_inches",
        "assist_pct",
        "turnover_pct",
        "screen_assists_per_36",
    ]
    assert similar.VIEWS["Rebounding & creation"].blocks == ["Rebounding", "Creation"]
    # Every block is a block of the model.
    names = {b.name for b in similarity.BLOCKS}
    assert all(set(v.blocks) <= names for v in similar.VIEWS.values())


def test_every_view_stat_has_a_header_a_format_and_a_glossary_hover():
    for view, spec in similar.VIEWS.items():
        if view == similar.OVERVIEW:
            continue
        for col in spec.stats:
            label, term = similar.VIEW_HEADERS[col]
            assert label, col
            assert term is None or term in glossary.TERMS, (col, term)
            assert col in similar._FORMATS, col


def test_the_overview_is_the_list_as_before():
    pool = pd.DataFrame(columns=[c for c in similar.COLUMNS if c not in ("rank", "similarity")])
    every = [b.name for b in similarity.BLOCKS]
    shown = similar.view_columns(similar.OVERVIEW, pool, every)
    assert shown.columns == similar.COLUMNS + similar.BLOCK_COLUMNS
    assert shown.missing == shown.sparse == []


def _pool(**columns) -> pd.DataFrame:
    """Ten players, each of `columns` filled with 1.0 for the first n of them."""
    data = {"player_id": range(10)}
    for col, n in columns.items():
        data[col] = [1.0] * n + [None] * (10 - n)
    return pd.DataFrame(data)


def test_a_view_drops_the_stats_the_season_lacks():
    stats = similar.VIEWS["Scoring style"].stats
    zones = stats[:4]
    play_types = stats[7:]
    # Shot zones for everyone, fouls drawn for nobody, play types for 8 of
    # the 10 (under similarity.MIN_COVERAGE), the rest missing from the pool.
    pool = _pool(
        **dict.fromkeys(zones, 10),
        threes_per_36=10,
        free_throw_rate=10,
        fouls_drawn_per_36=0,
        **dict.fromkeys(play_types, 8),
    )
    shown = similar.view_columns("Scoring style", pool, ["Shot diet"])
    assert shown.columns == [
        *similar.IDENTITY,
        *zones,
        "threes_per_36",
        "free_throw_rate",
        "shot_diet_match",
    ]
    assert shown.missing == ["fouls_drawn_per_36"]
    assert shown.sparse == play_types
    # The Play type block wasn't used, so its score has no column either.
    assert "play_type_match" not in shown.columns


def test_the_caption_says_why_each_stat_is_left_out():
    caption = similar.left_out_caption(["isolation_share", "post_up_share"], [], "2010-11")
    assert caption == (
        "Left out for 2010-11: Iso %, Post-up % (no Synergy play types before 2015-16)."
    )
    # A season after the source starts, with nobody having it: a published
    # warehouse older than the column.
    caption = similar.left_out_caption(["fouls_drawn_per_36"], ["spot_up_share"], "2023-24")
    assert caption == (
        "Left out for 2023-24: Fouls drawn/36 (not in this data yet); "
        "Spot-up % (too few 2023-24 players have it)."
    )
    caption = similar.left_out_caption(["rim_share", "contests_per_36"], [], "2010-11")
    assert "Rim share (no defender tracking before 2013-14)" in caption
    assert "Contests/36 (no hustle tracking before 2016-17)" in caption
    assert similar.left_out_caption([], [], "2024-25") == ""


def test_shares_print_as_percentages():
    table = pd.DataFrame({"rim_share": [0.4375], "steal_pct": [1.9], "player_name": ["A"]})
    shown = similar.display_table(table)
    assert shown["rim_share"].tolist() == [43.75]
    # Already in points, like TS%: unchanged.
    assert shown["steal_pct"].tolist() == [1.9]
    assert similar._FORMATS["height_inches"](83.0) == "6'11\""


def test_his_line_is_pinned_on_top_in_every_view(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    overview = list(_matches(at, player_id, season)["player_name"])
    pool = advanced.similarity_pool(season)
    floor = minutes_floor(pool)
    result = similarity.rank_similar(pool, player_id, floor, similar.N_DEFAULT)
    for view, spec in similar.VIEWS.items():
        _show(at, view)
        table = _table(at, player_id, season, view)
        expected = similar.view_columns(view, similarity.qualified(pool, floor), result.blocks)
        assert list(table.columns) == expected.columns, view
        me = table.iloc[0]
        assert me["player_name"] == name and me["rank"] == similar.REFERENCE_RANK
        # The same ranked list in every view.
        assert list(table["player_name"].iloc[1:]) == overview, view
        blocks = [similarity.block_column(b) for b in spec.blocks]
        for column in [c for c in blocks if c in table.columns]:
            assert pd.isna(me[column])
            assert table[column].iloc[1:].between(0, 100).all()
        if view != similar.OVERVIEW:
            # Each block the ranking used has its score in its view.
            assert [c for c in blocks if c in table.columns] == [
                similarity.block_column(b) for b in spec.blocks if b in result.blocks
            ]


def test_the_scoring_view_shows_shares_as_percentages(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    _show(at, "Scoring style")
    table = _table(at, player_id, season, "Scoring style")
    pool = advanced.similarity_pool(season)
    mine = pool[pool["player_id"] == player_id].iloc[0]
    assert table["restricted_area_share"].iloc[0] == pytest.approx(
        100 * mine["restricted_area_share"]
    )
    assert table[["restricted_area_share", "mid_range_share"]].max().max() <= 100


def test_the_view_survives_a_rerun_and_a_visit_to_another_tab(con):
    season, player_id, name = _qualified_player(con)
    at = _app(season, name)
    assert at.button_group(key=similar.SIMILAR_VIEW_KEY).value == similar.OVERVIEW
    _show(at, "Defense")
    at.slider(key=similar.SIMILAR_N_KEY).set_value(5).run()
    assert at.button_group(key=similar.SIMILAR_VIEW_KEY).value == "Defense"
    assert len(_matches(at, player_id, season, "Defense")) == 5
    at.session_state["players_tab__next"] = "Player"
    at.run()
    at.session_state["players_tab__next"] = "Similar players"
    at.run()
    assert not at.exception, at.exception
    assert at.button_group(key=similar.SIMILAR_VIEW_KEY).value == "Defense"
    assert "fouls_per_36" in _table(at, player_id, season, "Defense").columns


def test_a_season_before_the_tracking_sources_drops_their_columns(con):
    """1990-91 (in the CI fixtures too) predates shot locations, play
    types, fouls drawn and tracking: those views keep what the box score
    has and say what is left out."""
    season, player_id, name = _qualified_player(con, "1990-91")
    at = _app(season, name)
    _show(at, "Scoring style")
    table = _table(at, player_id, season, "Scoring style")
    # Three-point volume and FT rate still make a Shot diet block.
    assert list(table.columns) == [
        *similar.IDENTITY,
        "threes_per_36",
        "free_throw_rate",
        "shot_diet_match",
    ]
    caption = _captions(at)
    assert "no shot locations before 1996-97" in caption
    assert "no fouls drawn before 2005-06" in caption
    assert "no Synergy play types before 2015-16" in caption
    _show(at, "Defense")
    table = _table(at, player_id, season, "Defense")
    assert list(table.columns) == [
        *similar.IDENTITY,
        "steal_pct",
        "block_pct",
        "fouls_per_36",
        "defense_match",
    ]
    assert "no defender tracking before 2013-14" in _captions(at)
