"""The Players page's Compare tab (dashboard/views/players/compare.py),
rendered with AppTest against the real warehouse, and the data layer under
it.

Two player-seasons head to head: a radar of percentiles and the per-game
line. The tab states numbers and never calls a winner.
"""

import json
import shutil

import duckdb
import pandas as pd
import pytest
from streamlit.elements.lib import policies
from streamlit.testing.v1 import AppTest

from core import paths
from dashboard.lib import glossary
from dashboard.lib import theme as T
from dashboard.lib.advanced_metrics import minutes_floor
from dashboard.lib.data import core as data_core
from dashboard.lib.data import diagnosis, players, seasons
from dashboard.lib.defense_metrics import DEFENSE_METRICS, defense_percentiles
from dashboard.views.players import compare, search

SCRIPT = """
import streamlit as st
from dashboard.lib.data import seasons
from dashboard.views import players
with st.sidebar:
    st.selectbox("Season", seasons.seasons(), key="season")
players.render()
"""

PCT_COLUMNS = [
    "points_per_game",
    "true_shooting_pct",
    "rebound_pct",
    "assist_pct",
    "turnover_pct",
    "steal_pct",
    "block_pct",
    "threes_made_per_game",
]
SPOKE_NAMES = [
    "Scoring",
    "Efficiency",
    "Rebounding",
    "Playmaking",
    "Ball security",
    "Steals",
    "Blocks",
    "3-pt volume",
]
SPOKES = dict(zip(PCT_COLUMNS, SPOKE_NAMES, strict=True))
PCTILES = ", ".join(f"{c}_pctile" for c in PCT_COLUMNS)


def _app() -> AppTest:
    at = AppTest.from_string(SCRIPT, default_timeout=60)
    # The page draws only the active tab.
    at.session_state["players_tab"] = "Compare"
    at.run()
    assert not at.exception, at.exception
    return at


def _caption(at: AppTest) -> str:
    # The Compare tab, found by its label rather than its position.
    tab = next(t for t in at.tabs if t.label == "Compare")
    return " ".join(c.value for c in tab.caption)


def _charts(at: AppTest, kind: str) -> list[dict]:
    return [
        f
        for f in (json.loads(c.proto.spec) for c in at.get("plotly_chart"))
        if f["data"] and f["data"][0]["type"] == kind
    ]


def _radars(at: AppTest) -> list[dict]:
    return _charts(at, "scatterpolar")


def _bars(at: AppTest) -> dict:
    # The per-game line is the bar chart whose first row is points.
    (found,) = (c for c in _charts(at, "bar") if c["data"][0]["y"] == ["PTS"])
    return found


def _top_two(con, season: str) -> list[tuple[int, str]]:
    return con.execute(
        """
        select player_id, player_name
        from main_marts.mart_player_percentiles
        where season = ? and is_qualified
        order by points_per_game desc, player_id
        limit 2
        """,
        [season],
    ).fetchall()


SEASON_KEYS = {compare.A_KEY: compare.A_SEASON_KEY, compare.B_KEY: compare.B_SEASON_KEY}


def _pick(season: str, player_id: int, at: AppTest, key: str) -> None:
    """Choose the player in the side's box, then that season beside it."""
    at.selectbox(key=key).select(player_id).run()
    assert not at.exception, at.exception
    at.selectbox(key=SEASON_KEYS[key]).select(season).run()
    assert not at.exception, at.exception


def _side(at: AppTest, key: str) -> tuple[str, int]:
    """(season, player_id) a side shows."""
    return at.selectbox(key=SEASON_KEYS[key]).value, at.selectbox(key=key).value


def _open_tab(at: AppTest, label: str) -> None:
    """Switch tabs the way the page itself does (lib.tabs.open_tab)."""
    at.session_state["players_tab__next"] = label
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["players_tab"] == label


def _page_player(at: AppTest) -> tuple[str | None, int | None]:
    """(season, player_id) of the page's player, the Player tab's."""
    state = at.session_state
    return (
        state.get(search.PLAYER_SEASON_KEY),
        state.get(search.PLAYER_ID_KEY),
    )


def _retired(con) -> tuple[int, str, str]:
    """(player_id, name, last season) of a player who is retired (no line in
    the newest season) and was never one of a season's top 20 scorers, so
    the old picker's lists never held him. Qualified in his last season, so
    he gets a radar trace."""
    row = con.execute(
        """
        with ranked as (
            select player_id,
                   row_number() over (partition by season
                                      order by points_per_game desc, player_id) as rank
            from main_marts.mart_player_percentiles
            where is_qualified
        ),
        last as (
            select player_id, max(season) as season
            from main_marts.mart_player_percentiles
            group by player_id
        )
        select p.player_id, p.player_name, p.season
        from main_marts.mart_player_percentiles p
        join last using (player_id, season)
        where p.is_qualified
          and p.season < (select max(season) from main_marts.mart_player_percentiles)
          and p.player_id not in (select player_id from ranked where rank <= 20)
        order by p.season desc, p.points_per_game desc, p.player_id
        limit 1
        """
    ).fetchone()
    assert row, "the warehouse should hold a retired player off every top 20"
    return int(row[0]), row[1], row[2]


# --- Data layer ---------------------------------------------------------------


def test_top_scorers_are_the_qualified_players_by_points(con):
    season = seasons.latest_season()
    top = diagnosis.top_scorers(season, 5)
    assert len(top) == 5
    assert top["points_per_game"].is_monotonic_decreasing
    assert list(zip(top["player_id"][:2], top["player"][:2], strict=True)) == _top_two(con, season)


def test_compare_line_has_the_line_the_percentiles_and_minutes(con):
    season = seasons.latest_season()
    pid = _top_two(con, season)[0][0]
    row = diagnosis.compare_line(season, pid)
    assert row is not None and bool(row["is_qualified"])
    for col in PCT_COLUMNS:
        assert 0 <= row[f"{col}_pctile"] <= 100
    assert row["minutes_per_game"] > 10 and row["games_played"] > 0
    assert diagnosis.compare_line("1800-01", pid) is None


def test_compare_seasons_are_his_percentile_seasons_newest_first(con):
    pid, _, last = _retired(con)
    expected = [
        r[0]
        for r in con.execute(
            "select season from main_marts.mart_player_percentiles "
            "where player_id = ? order by season desc",
            [pid],
        ).fetchall()
    ]
    assert diagnosis.compare_seasons(pid) == expected
    assert expected[0] == last
    assert diagnosis.compare_seasons(-1) == []


def test_a_side_opens_on_the_sidebar_season_if_he_played_it_else_his_latest(con):
    season = seasons.latest_season()
    pid, _, last = _retired(con)
    assert compare.default_season(pid, season) == last
    assert (
        compare.default_season(pid, diagnosis.compare_seasons(pid)[-1])
        == (diagnosis.compare_seasons(pid)[-1])
    )
    top = _top_two(con, season)[0][0]
    assert compare.default_season(top, season) == season
    assert compare.default_season(-1, season) is None


# --- The tab ---------------------------------------------------------------------


def test_it_opens_on_the_sidebars_two_top_scorers_with_a_radar_and_the_line(con):
    at = _app()
    season = at.selectbox(key="season").value
    (a_id, a_name), (b_id, b_name) = _top_two(con, season)
    assert _side(at, compare.A_KEY) == (season, a_id)
    assert _side(at, compare.B_KEY) == (season, b_id)

    (radar,) = _radars(at)
    assert [t["name"] for t in radar["data"]] == [f"{a_name} {season}", f"{b_name} {season}"]
    assert radar["data"][0]["theta"][:-1] == SPOKE_NAMES
    assert radar["layout"]["polar"]["radialaxis"]["range"] == [0, 100]
    hover = radar["data"][0]["customdata"][1]
    assert hover.startswith("TS% ") and hover.endswith(" percentile")

    bars = _bars(at)
    assert [t["y"][0] for t in bars["data"]][::2] == [label for label, _ in compare.STAT_LINE]
    assert compare.METHOD in _caption(at)
    # Opening the tab chooses nobody: the Player tab keeps its own default.
    assert _page_player(at) == (None, None)


def test_each_side_is_one_box_of_every_player_and_one_season_box(con):
    at = _app()
    tab = next(t for t in at.tabs if t.label == "Compare")
    assert not tab.text_input
    assert [b.key for b in tab.selectbox] == [
        compare.A_KEY,
        compare.A_SEASON_KEY,
        compare.B_KEY,
        compare.B_SEASON_KEY,
    ]
    labels = search.career_labels()
    (everyone,) = con.execute(
        "select count(distinct player_id) from main_marts.mart_player_season"
    ).fetchone()
    for key in (compare.A_KEY, compare.B_KEY):
        box = at.selectbox(key=key)
        # Every player, the page search's players, named with his career span.
        assert box.options == list(labels.values())
        assert list(labels) == list(search.player_labels())
        assert len(box.options) == everyone
        assert box.proto.filter_mode == at.selectbox(key="players_search").proto.filter_mode
    a_id = at.selectbox(key=compare.A_KEY).value
    assert at.selectbox(key=compare.A_SEASON_KEY).options == diagnosis.compare_seasons(a_id)


def test_the_tab_draws_no_widget_state_warning(con, monkeypatch):
    """Every box takes its value from session state and none from a default,
    so Streamlit never logs that a widget had both."""
    warned = []
    monkeypatch.setattr(policies, "_shown_default_value_warning", False)
    monkeypatch.setattr(policies._LOGGER, "warning", lambda *a, **k: warned.append(a))
    at = _app_with_player(seasons.latest_season(), _top_two(con, seasons.latest_season())[0][0])
    pid, _, last = _retired(con)
    _pick(last, pid, at, compare.A_KEY)
    _pick(last, pid, at, compare.B_KEY)
    _open_tab(at, "Player")
    _open_tab(at, "Compare")
    assert warned == []


def test_the_player_boxes_name_each_player_with_his_career_span(con):
    """No team or single season in the box, which could contradict the
    season picked beside it; the page search keeps its own label."""
    pid, _, last = _retired(con)
    name, first = con.execute(
        "select any_value(player_name), min(season) from main_marts.mart_player_season "
        "where player_id = ?",
        [pid],
    ).fetchone()
    label = search.career_labels()[pid]
    assert label.startswith(f"{name}") and label.split(" · ")[1].startswith(
        f"{first} to {last}" if first != last else last
    )
    assert search.player_labels()[pid].endswith(f" · {last}")
    assert search.player_labels()[pid] != label


def test_career_labels_fold_accents_span_one_season_and_tell_clashes_apart(monkeypatch):
    index = pd.DataFrame(
        {
            "player_id": [1, 2, 3, 4],
            "player": ["Nikola Jokić", "John Smith", "John Smith", "John Smith"],
            "team": ["DEN", "BOS", "BOS", "NYK"],
            "latest_season": ["2026-27", "1990-91", "1990-91", "1990-91"],
            "first_season": ["2015-16", "1985-86", "1985-86", "1990-91"],
        }
    )
    monkeypatch.setattr(search.players, "all_players_index", lambda: index)
    assert search.career_labels() == {
        1: "Nikola Jokić (Nikola Jokic) · 2015-16 to 2026-27",
        2: "John Smith · 1985-86 to 1990-91 · #2",
        3: "John Smith · 1985-86 to 1990-91 · #3",
        4: "John Smith · 1990-91",
    }
    # The page search's labels are unchanged: name, team, latest season.
    assert search.player_labels()[1] == "Nikola Jokić (Nikola Jokic) · DEN · 2026-27"
    assert search.player_labels()[4] == "John Smith · NYK · 1990-91"


def test_side_b_keeps_its_pick_while_another_tab_is_open(con):
    season = seasons.latest_season()
    pid, _, _ = _retired(con)
    older = diagnosis.compare_seasons(pid)[-1]
    at = _app()
    _pick(older, pid, at, compare.B_KEY)
    a_before = _side(at, compare.A_KEY)
    _open_tab(at, "Player")
    _open_tab(at, "All players")
    _open_tab(at, "Compare")
    assert _side(at, compare.B_KEY) == (older, pid)
    # Sent to the browser with the boxes, not only kept on the server.
    assert at.selectbox(key=compare.B_KEY).proto.set_value
    assert at.selectbox(key=compare.B_SEASON_KEY).proto.set_value
    # Side A wasn't held: it opens on its default again.
    assert _side(at, compare.A_KEY) == a_before == (season, _top_two(con, season)[0][0])
    assert _bars(at)["data"][1]["name"].endswith(older)


def test_a_retired_player_off_every_top_20_can_be_picked_on_each_side(con):
    pid, name, last = _retired(con)
    at = _app()
    season = at.selectbox(key="season").value
    for key in (compare.A_KEY, compare.B_KEY):
        at.selectbox(key=key).select(pid).run()
        assert not at.exception, at.exception
        # He didn't play the sidebar season, so the side opens on his last.
        assert _side(at, key) == (last, pid)
        assert at.selectbox(key=SEASON_KEYS[key]).options == diagnosis.compare_seasons(pid)
    names = [t["name"] for t in _bars(at)["data"][:2]]
    assert names == [f"{name} {last}", f"{name} {last}"]
    assert last != season


def test_a_new_player_resets_the_season_box_to_his_default(con):
    at = _app()
    season = at.selectbox(key="season").value
    top_id = _top_two(con, season)[0][0]
    older = diagnosis.compare_seasons(top_id)[-1]
    for key in (compare.A_KEY, compare.B_KEY):
        _pick(older, top_id, at, key)
        assert _side(at, key) == (older, top_id)
        # A retired player: his last season, not the old pick's season.
        pid, _, last = _retired(con)
        at.selectbox(key=key).select(pid).run()
        assert not at.exception, at.exception
        assert _side(at, key) == (last, pid)
        # Back to a player of the sidebar season: the sidebar season.
        at.selectbox(key=key).select(top_id).run()
        assert not at.exception, at.exception
        assert _side(at, key) == (season, top_id)


def _app_with_player(season: str, player_id: int, player_season: str | None = None) -> AppTest:
    """The Compare tab with `player_id` open in the Player tab at
    `player_season` (default `season`, the sidebar's), as the search or a
    row click leaves it."""
    at = AppTest.from_string(SCRIPT, default_timeout=60)
    at.session_state["season"] = season
    at.session_state[search.PLAYER_ID_KEY] = player_id
    at.session_state[search.PLAYER_SEASON_KEY] = player_season or season
    at.session_state[search.PLAYER_PICKED_AT_KEY] = season
    at.session_state["players_tab"] = "Compare"
    at.run()
    assert not at.exception, at.exception
    return at


def test_with_a_player_open_side_a_opens_on_him_even_off_the_top_scorers(con):
    season = seasons.latest_season()
    # A qualified player well outside the top scorers.
    pid, name = con.execute(
        """
        select player_id, player_name from main_marts.mart_player_percentiles
        where season = ? and is_qualified
        order by points_per_game, player_id limit 1
        """,
        [season],
    ).fetchone()
    at = _app_with_player(season, pid)
    assert _side(at, compare.A_KEY) == (season, pid)
    # B opens on the season's top scorer, and the two are compared.
    top_id = _top_two(con, season)[0][0]
    assert _side(at, compare.B_KEY) == (season, top_id)
    (radar,) = _radars(at)
    assert radar["data"][0]["name"] == f"{name} {season}"


def test_with_a_player_open_at_an_older_season_side_a_opens_there(con):
    pid, name, last = _retired(con)
    at = _app_with_player(seasons.latest_season(), pid, last)
    assert _side(at, compare.A_KEY) == (last, pid)
    assert _bars(at)["data"][0]["name"] == f"{name} {last}"


def test_with_the_top_scorer_open_side_b_opens_on_the_next_one(con):
    season = seasons.latest_season()
    (a_id, _), (b_id, _) = _top_two(con, season)
    at = _app_with_player(season, a_id)
    assert _side(at, compare.A_KEY) == (season, a_id)
    assert _side(at, compare.B_KEY) == (season, b_id)


def test_a_pick_on_side_a_becomes_the_page_player_without_leaving_the_tab(con):
    season = seasons.latest_season()
    (a_id, _), (b_id, b_name) = _top_two(con, season)
    at = _app_with_player(season, a_id)
    at.session_state[search.PLAYER_SCOPE_KEY] = "Career"
    at.selectbox(key=compare.A_KEY).select(b_id).run()
    assert not at.exception, at.exception
    assert _side(at, compare.A_KEY) == (season, b_id)
    assert _page_player(at) == (season, b_id)
    assert at.session_state[search.PLAYER_PICKED_AT_KEY] == season
    assert at.session_state[search.PLAYER_SCOPE_KEY] == "Season"
    assert at.session_state["players_tab"] == "Compare"
    assert "players_tab__next" not in at.session_state

    # A season pick on side A moves the page's player to it, still on Compare.
    older = diagnosis.compare_seasons(b_id)[-1]
    at.selectbox(key=compare.A_SEASON_KEY).select(older).run()
    assert not at.exception, at.exception
    assert _page_player(at) == (older, b_id)
    assert at.session_state["players_tab"] == "Compare"
    # The radar names the new pick, and the Player tab shows him there.
    assert _bars(at)["data"][0]["name"] == f"{b_name} {older}"
    _open_tab(at, "Player")
    texts = " ".join(m.value for m in at.markdown)
    assert b_name in texts and older in texts
    # Back on Compare, side A is still him at that season.
    _open_tab(at, "Compare")
    assert _side(at, compare.A_KEY) == (older, b_id)


def test_a_pick_on_side_a_with_nobody_chosen_chooses_him(con):
    pid, _, last = _retired(con)
    at = _app()
    assert _page_player(at) == (None, None)
    at.selectbox(key=compare.A_KEY).select(pid).run()
    assert not at.exception, at.exception
    assert _page_player(at) == (last, pid)
    assert at.session_state["players_tab"] == "Compare"


def test_side_b_never_touches_the_page_player(con):
    season = seasons.latest_season()
    pid, _, last = _retired(con)
    # Nobody chosen: B's picks choose nobody.
    at = _app()
    _pick(last, pid, at, compare.B_KEY)
    assert _page_player(at) == (None, None)
    # A player chosen: he stays, and so does side A.
    a_id = _top_two(con, season)[0][0]
    at = _app_with_player(season, a_id)
    _pick(diagnosis.compare_seasons(pid)[-1], pid, at, compare.B_KEY)
    assert _page_player(at) == (season, a_id)
    assert _side(at, compare.A_KEY) == (season, a_id)


def test_a_new_pick_in_the_search_moves_side_a_to_him(con):
    season = seasons.latest_season()
    (_, (b_id, _)) = _top_two(con, season)
    at = _app()
    # Side A's own pick first, so a stale box value is there to lose.
    at.selectbox(key=compare.A_KEY).select(b_id).run()
    assert not at.exception, at.exception
    pid, _, last = _retired(con)
    # The page search opens the Player tab on him.
    at.selectbox(key="players_search").select(pid).run()
    assert not at.exception, at.exception
    assert at.session_state["players_tab"] == "Player"
    _open_tab(at, "Compare")
    assert _side(at, compare.A_KEY) == (last, pid)
    assert _side(at, compare.B_KEY)[1] != pid


def test_a_page_player_changed_while_compare_is_open_wins_over_side_as_box(con):
    """Side A's box still holds its own pick when something else moves the
    page's player on a run that draws Compare (here the sidebar season,
    which takes the Player tab's player to it): the newer page player wins."""
    # A player with two seasons the sidebar offers (the fixture warehouse
    # has a few seasons years apart, so not necessarily back to back).
    row = con.execute(
        """
        select player_id, min(season), max(season)
        from main_marts.mart_player_percentiles
        where season in (select distinct season from main_staging.stg_team_game_logs)
        group by player_id
        having count(*) >= 2
        order by max(points_per_game) desc, player_id limit 1
        """
    ).fetchone()
    assert row, "the warehouse should hold a player with two seasons"
    a_id, earlier, later = row
    at = _app_with_player(later, a_id)
    assert _side(at, compare.A_KEY) == (later, a_id)
    at.selectbox(key="season").select(earlier).run()
    assert not at.exception, at.exception
    assert _side(at, compare.A_KEY) == (earlier, a_id)
    # And straight after, a direct change of the page's player.
    pid, _, last = _retired(con)
    at.session_state[search.PLAYER_ID_KEY] = pid
    at.session_state[search.PLAYER_SEASON_KEY] = last
    at.run()
    assert not at.exception, at.exception
    assert _side(at, compare.A_KEY) == (last, pid)


def _oklab(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    lin = []
    for i in (0, 2, 4):
        c = int(h[i : i + 2], 16) / 255
        lin.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = lin
    lms = (
        (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3),
        (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3),
        (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3),
    )
    return (
        0.2104542553 * lms[0] + 0.7936177850 * lms[1] - 0.0040720468 * lms[2],
        1.9779984951 * lms[0] - 2.4285922050 * lms[1] + 0.4505937099 * lms[2],
        0.0259040371 * lms[0] + 0.7827717662 * lms[1] - 0.8086757660 * lms[2],
    )


def _distance(a: str, b: str) -> float:
    """Perceptual distance, OKLab x 100 (the dataviz validator's scale)."""
    return 100 * sum((x - y) ** 2 for x, y in zip(_oklab(a), _oklab(b), strict=True)) ** 0.5


def _side_colours(at: AppTest) -> tuple[list[str], list[str]]:
    """The radar's two outline colours and the per-game line's first row's
    two bar colours, A first."""
    (radar,) = _radars(at)
    bars = _bars(at)
    return (
        [t["line"]["color"] for t in radar["data"]],
        [t["marker"]["color"] for t in bars["data"][:2]],
    )


def test_the_side_colours_are_a_fixed_pair_far_apart():
    a, b = compare.SIDE_COLORS
    assert (a, b) == (T.SERIES[0], T.SERIES[1])
    # The dataviz normal-vision floor is 15; the pair measures about 32.
    assert _distance(a, b) >= 15
    # Why not team colours: the Heat's and the Lakers' are a few points apart,
    # so LeBron's two teams drew two golds.
    assert _distance(T.team_color("MIA"), T.team_color("LAL")) < 15


def test_each_side_wears_its_side_colour_even_with_one_player_on_both(con):
    at = _app()
    season = at.selectbox(key="season").value
    pair = list(compare.SIDE_COLORS)
    assert _side_colours(at) == (pair, pair)
    # The same player and team on both sides keeps the two colours apart.
    a_id = _top_two(con, season)[0][0]
    _pick(season, a_id, at, compare.B_KEY)
    assert _side(at, compare.A_KEY) == _side(at, compare.B_KEY)
    assert _side_colours(at) == (pair, pair)


@pytest.mark.full_warehouse
def test_one_player_in_two_seasons_on_close_team_colours_gets_both_side_colours(con):
    """The reported case: LeBron's 2012-13 Heat season against his 2019-20
    Lakers season, two teams whose colours are both gold."""
    (pid,) = con.execute(
        "select distinct player_id from main_marts.mart_player_percentiles "
        "where player_name = 'LeBron James'"
    ).fetchone()
    at = _app()
    _pick("2012-13", pid, at, compare.A_KEY)
    _pick("2019-20", pid, at, compare.B_KEY)
    pair = list(compare.SIDE_COLORS)
    assert _side_colours(at) == (pair, pair)
    # The legend tells the sides apart in words too.
    (radar,) = _radars(at)
    assert [t["name"] for t in radar["data"]] == ["LeBron James 2012-13", "LeBron James 2019-20"]


def test_changing_both_pickers_changes_both_sides(con):
    at = _app()
    season = at.selectbox(key="season").value
    ids = [pid for pid, _ in _top_two(con, season)]
    (a_id, a_name, a_season), (b_id, b_name, b_season) = con.execute(
        """
        select player_id, player_name, season
        from main_marts.mart_player_percentiles
        where is_qualified and season = (select min(season) from main_marts.mart_player_percentiles
                                         where is_qualified and rebound_pct_pctile is not null)
        order by points_per_game desc, player_id limit 2
        """
    ).fetchall()
    _pick(a_season, a_id, at, compare.A_KEY)
    assert _side(at, compare.A_KEY) == (a_season, a_id)
    # B did not move.
    assert _side(at, compare.B_KEY) == (season, ids[1])
    _pick(b_season, b_id, at, compare.B_KEY)
    names = [t["name"] for t in _radars(at)[0]["data"]]
    assert names == [f"{a_name} {a_season}", f"{b_name} {b_season}"]
    assert compare.METHOD in _caption(at)


def test_a_player_below_the_games_cut_shows_his_line_but_no_radar_trace(con):
    at = _app()
    season = at.selectbox(key="season").value
    pid, name = con.execute(
        """
        select player_id, player_name
        from main_marts.mart_player_percentiles
        where season = ? and not is_qualified
        order by games_played desc, player_id limit 1
        """,
        [season],
    ).fetchone()
    _pick(season, pid, at, compare.A_KEY)
    # He is named with the reason, and the other side is traced alone.
    assert any(compare.NOT_QUALIFIED in m.value for m in at.markdown)
    (radar,) = _radars(at)
    assert len(radar["data"]) == 1 and name not in radar["data"][0]["name"]
    # His numbers are still on the bars.
    bars = _bars(at)
    assert len(bars["data"]) == 2 * len(compare.STAT_LINE)
    assert bars["data"][0]["name"] == f"{name} {season}"
    assert bars["data"][0]["text"][0] != "-"


def test_with_neither_player_qualified_there_is_no_radar_but_the_line_stays(con):
    at = _app()
    season = at.selectbox(key="season").value
    rows = con.execute(
        """
        select player_id, player_name
        from main_marts.mart_player_percentiles
        where season = ? and not is_qualified
        order by games_played desc, player_id limit 2
        """,
        [season],
    ).fetchall()
    for key, (pid, _name) in zip((compare.A_KEY, compare.B_KEY), rows, strict=True):
        _pick(season, pid, at, key)
    assert not _radars(at)
    assert any("no radar" in i.value for i in at.info)
    assert len(_bars(at)["data"]) == 2 * len(compare.STAT_LINE)


def test_a_season_without_advanced_stats_draws_only_the_axes_both_sides_have(con):
    at = _app()
    rows = con.execute(
        f"""
        select player_id, player_name, season, {PCTILES}
        from main_marts.mart_player_percentiles
        where is_qualified and rebound_pct_pctile is null
          and points_per_game_pctile is not null and true_shooting_pct_pctile is not null
          and threes_made_per_game_pctile is not null
        order by points_per_game desc
        limit 1
        """
    ).fetchall()
    assert rows, "the warehouse should hold a season without a rebound rate"
    pid, _name, season, *pctiles = rows[0]
    _pick(season, pid, at, compare.A_KEY)
    expected = [SPOKES[c] for c, p in zip(PCT_COLUMNS, pctiles, strict=True) if p is not None]
    assert 3 <= len(expected) < 8
    (radar,) = _radars(at)
    # Only the spokes both players have, on both outlines.
    assert radar["data"][0]["theta"][:-1] == expected
    assert radar["data"][1]["theta"][:-1] == expected
    missing = [s for s in SPOKE_NAMES if s not in expected]
    assert f"Not available for {season}: {', '.join(missing)}" in _caption(at)


def test_two_spokes_or_fewer_leave_the_bars_and_one_notice(con):
    at = _app()
    have = " + ".join(f"({c}_pctile is not null)::int" for c in PCT_COLUMNS)
    rows = con.execute(
        f"""
        select player_id, player_name, season
        from main_marts.mart_player_percentiles
        where is_qualified and {have} < 3
        order by points_per_game desc
        limit 1
        """
    ).fetchall()
    assert rows, "the warehouse should hold a qualified season with almost no percentiles"
    pid, _name, season = rows[0]
    _pick(season, pid, at, compare.A_KEY)
    assert not _radars(at)
    assert any("Too few percentiles" in i.value for i in at.info)
    assert len(_bars(at)["data"]) == 2 * len(compare.STAT_LINE)


def test_the_same_player_season_on_both_sides_renders_with_a_hint(con):
    at = _app()
    season, a_id = _side(at, compare.A_KEY)
    _pick(season, a_id, at, compare.B_KEY)
    assert "same player-season" in _caption(at)
    (radar,) = _radars(at)
    first, second = (t["line"]["color"] for t in radar["data"])
    assert first != second  # still told apart
    assert radar["data"][0]["r"] == radar["data"][1]["r"]


def test_every_stat_label_has_a_glossary_term():
    for axis in compare.RADAR_AXES:
        assert axis.term in glossary.TERMS and axis.column in compare.METRICS
    for _, column in compare.STAT_LINE:
        assert compare.METRICS[column].term in glossary.TERMS
    assert "Player percentile" in glossary.TERMS


def test_the_page_carries_the_hovers(con):
    at = _app()
    html = " ".join(m.value for m in at.markdown)
    for term in ("Player percentile", "PTS", "MIN", "TS%"):
        assert glossary.TERMS[term][:30] in html


# --- The Scoring, Advanced and Defense views ----------------------------------


def _open_view(at: AppTest, view: str) -> AppTest:
    at.button_group(key=compare.VIEW_KEY).set_value(view).run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("view", list(compare.STAT_GROUPS))
def test_each_view_swaps_the_radar_for_its_stats(con, view):
    at = _open_view(_app(), view)
    assert not _radars(at)
    drawn = {t["y"][0] for c in _charts(at, "bar") for t in c["data"]}
    labels = {compare.METRICS[c].label for c in compare.STAT_GROUPS[view]}
    assert drawn and drawn <= labels
    # Percentiles: every bar sits on the 0-100 scale.
    assert all(0 <= t["x"][0] <= 100 for c in _charts(at, "bar") for t in c["data"])


def test_every_group_stat_has_a_label_and_a_glossary_term():
    for columns in compare.STAT_GROUPS.values():
        for column in columns:
            assert compare.METRICS[column].term in glossary.TERMS


def test_defense_ranks_match_the_player_tab(con):
    """The two tabs show the same stat for the same player: one percentile."""
    (season,) = con.execute("select max(season) from main_marts.mart_player_defense").fetchone()
    pool = players.player_defense(season)
    floor = minutes_floor(pool)
    ranked_pool = pool[pool["minutes"] >= floor]
    assert len(ranked_pool)
    for _, me in ranked_pool.head(5).iterrows():
        theirs = {
            DEFENSE_METRICS[label][0]: pct for label, pct, _ in defense_percentiles(me, ranked_pool)
        }
        mine = compare.ranked_stats(season, int(me["player_id"]), compare.STAT_GROUPS["Defense"])
        shared = set(theirs) & set(mine.percentiles)
        assert shared
        for column in shared:
            assert mine.percentiles[column] == pytest.approx(theirs[column]), column


def test_a_player_under_the_minutes_floor_shows_numbers_without_a_rank(con):
    (season,) = con.execute("select max(season) from main_marts.mart_player_season").fetchone()
    pid = con.execute(
        "select player_id from main_marts.mart_player_season where season = ? "
        "order by minutes, player_id limit 1",
        [season],
    ).fetchone()[0]
    ranked = compare.ranked_stats(season, pid, ("points_per_game", "steal_pct"))
    assert ranked.under_floor
    assert ranked.values["points_per_game"] is not None
    assert set(ranked.percentiles.values()) == {None}


def test_a_season_before_tracking_names_what_it_lacks(con):
    at = _app()
    pid, season = con.execute(
        "select player_id, season from main_marts.mart_player_percentiles "
        "where season < '2013-14' and is_qualified "
        "order by season desc, points_per_game desc limit 1"
    ).fetchone()
    _pick(season, pid, at, compare.A_KEY)
    _open_view(at, "Defense")
    caption = _caption(at)
    assert "Not available for" in caption and "Deflections/36" in caption


@pytest.fixture
def warehouse_without_percentiles(con, tmp_path):
    """A copy of the real warehouse as published before the percentiles mart."""
    real = paths.warehouse_path()
    path = tmp_path / real.name
    shutil.copyfile(real, path)
    copy = duckdb.connect(str(path))
    copy.execute("drop table main_marts.mart_player_percentiles")
    copy.close()
    with data_core.use_warehouse(path):
        yield path


def test_without_the_percentiles_mart_the_tab_shows_one_notice(warehouse_without_percentiles):
    assert not diagnosis.percentiles_available()
    at = _app()
    assert any("player compare arrives with the next data refresh" in i.value for i in at.info)
    assert not _radars(at)
