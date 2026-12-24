"""dashboard/views/games/game.py: one game from the web address, and the way
back."""

from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard.lib import nav
from dashboard.lib.data import core as data_core
from dashboard.lib.data import games as game_data
from dashboard.lib.state import GAMES_FROM_KEY, SEASON_KEY

SCRIPT = """
import streamlit as st
from dashboard.lib.data import seasons
from dashboard.views import games
st.selectbox("Season", seasons.seasons(), key="season")
games.render_game()
"""
SEASON, OTHER = "2030-31", "2029-30"
GAMES = 2
CHARTED, PLAIN, OLD = "0023000000", "0023000001", "0022900000"

_BOX = [
    "team_abbreviation",
    "team_id",
    "player_name",
    "player_id",
    "minutes_played",
    "points",
    "total_rebounds",
    "assists",
    "steals",
    "blocks",
    "turnovers",
    "field_goals_made",
    "field_goals_attempted",
    "three_pointers_made",
    "three_pointers_attempted",
    "free_throws_made",
    "free_throws_attempted",
    "plus_minus",
]


def _score(season: str, i: int, home: str = "BOS") -> dict:
    return {
        "season": season,
        "game_id": f"002{season[2:4]}{i:05d}",
        "game_date": pd.Timestamp(date(int(season[:4]), 10, 20) + timedelta(days=i)),
        "home_team_id": 1,
        "home_team_abbreviation": home,
        "away_team_id": 2,
        "away_team_abbreviation": "NYK",
        "home_points": 110,
        "away_points": 99,
    }


@pytest.fixture
def warehouse(tmp_path):
    """A season of 2 games, NYK at BOS except the first (at CHA),
    and one game the season before. Two have box scores, one has charts."""
    path = tmp_path / "games.duckdb"
    scores = [_score(SEASON, i, "CHA" if i == 0 else "BOS") for i in range(GAMES)]
    box = [
        [game, team, tid, name, pid, 30, pts, 5, 4, 1, 1, 2, 8, 15, 2, 5, 3, 4, 6]
        for game, home in ((CHARTED, "CHA"), (PLAIN, "BOS"))
        for team, tid, name, pid, pts in (
            ("NYK", 2, "Away Star", 1, 31),
            ("NYK", 2, "Away Bench", 2, 6),
            (home, 1, "Home Star", 3, 28),
        )
    ]
    play = {
        "game_id": CHARTED,
        "action_number": 1,
        "action_id": 1,
        "period": 1,
        "game_clock": "PT11M40.00S",
        "team_tricode": "CHA",
        "player_name": "Home Star",
        "action_type": "Made Shot",
        "description": "Star 5' Layup",
        "is_field_goal": True,
        "shot_result": "Made",
        "shot_distance_ft": 5,
        "shot_x": 0,
        "shot_y": 10,
        "score_home": 2,
        "score_away": 0,
    }
    tables = {
        "main_marts.fct_team_game": pd.DataFrame([*scores, _score(OTHER, 0)]),
        "main_staging.stg_team_game_logs": pd.DataFrame({"season": [SEASON, OTHER]}),
        "main_staging.stg_play_by_play": pd.DataFrame([play]),
        "main_staging.stg_player_game_logs": pd.DataFrame(box, columns=["game_id", *_BOX]),
    }
    con = duckdb.connect(str(path))
    for schema in ("main_staging", "main_marts"):
        con.execute(f"create schema {schema}")
    for name, df in tables.items():
        con.register("df_view", df)
        con.execute(f"create table {name} as select * from df_view")
        con.unregister("df_view")
    con.close()
    with data_core.use_warehouse(path):
        yield path


@pytest.fixture
def sent(monkeypatch):
    """Where nav sent the reader, without a running app."""
    out: list = []
    monkeypatch.setattr(nav, "_PAGES", {n: n for n in ("games", "overview")})
    monkeypatch.setattr(
        st, "switch_page", lambda p, query_params=None: out.append((p, query_params))
    )
    return out


def _app(game: str, **state) -> AppTest:
    at = AppTest.from_string(SCRIPT, default_timeout=60)
    at.session_state[SEASON_KEY] = SEASON
    for key, value in state.items():
        at.session_state[key] = value
    at.query_params["id"] = game
    at.run()
    assert not at.exception, at.exception
    return at


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_an_open_game_comes_first_and_alone(warehouse, sent):
    at = _app(CHARTED)
    text = _text(at)
    order = [
        text.index(s) for s in ("NYK at CHA", "Away Star</b> 31 pts", "Box score", "Game flow")
    ]
    assert order == sorted(order)
    assert len(at.get("plotly_chart")) == 2


def test_a_game_without_charts_just_leaves_them_out(warehouse, sent):
    at = _app(PLAIN)
    assert "Box score" in _text(at) and "Game flow" not in _text(at)
    assert not at.info


def test_back_returns_to_where_the_game_was_opened(warehouse, sent):
    origin = {"label": "Wed, Dec 23", "page": "games", "query": {"day": "2030-10-21"}}
    at = _app(PLAIN, **{GAMES_FROM_KEY: origin})
    assert at.button(key="games_back").label == "Back to Wed, Dec 23"
    at.button(key="games_back").click().run()
    assert sent == [("games", {"day": "2030-10-21"}), ("games", None)]


def test_a_shared_link_opens_a_game_from_another_season(warehouse, sent):
    at = _app(OLD)
    assert OTHER in _text(at) and "No box score for this game." in [c.value for c in at.caption]
    at.button(key="games_back").click().run()
    assert at.session_state[SEASON_KEY] == OTHER
    assert sent[0] == ("games", {"day": "2029-10-20"})  # the game's own day


def test_moving_the_season_box_leaves_for_the_scores(warehouse, sent):
    at = _app(CHARTED)
    assert not sent
    at.selectbox(key=SEASON_KEY).select(OTHER).run()
    assert not at.exception, at.exception
    assert sent[0] == ("games", None)


def test_an_unknown_game_says_so_and_offers_the_way_back(warehouse, sent):
    at = _app("nope")
    assert len(at.info) == 1
    assert at.button(key="games_back").label == "Back to Games"


def test_plays_come_in_the_order_they_happened(warehouse):
    con = duckdb.connect(str(warehouse))
    # action_number steps back in most real games; action_id never does.
    con.execute(
        "insert into main_staging.stg_play_by_play by name "
        "select * replace (900 as action_number, 2 as action_id) from main_staging.stg_play_by_play "
        "union all by name "
        "select * replace (5 as action_number, 3 as action_id) from main_staging.stg_play_by_play"
    )
    con.close()
    data_core.clear_caches()
    assert game_data.game_pbp(CHARTED)["action_id"].tolist() == [1, 2, 3]
