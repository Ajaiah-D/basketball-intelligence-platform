"""The Teams page's Scouting tab, rendered with AppTest against the fixture
or full warehouse (2024-25 has team scouting data), and against a warehouse
without the scouting marts."""

import duckdb
from streamlit.testing.v1 import AppTest

from dashboard.lib.data import core as data_core
from dashboard.views.teams.common import TEAMS_TAB_KEY

SCRIPT = """
from dashboard.views import teams
teams.render()
"""


def _scouting_app(season: str) -> AppTest:
    at = AppTest.from_string(SCRIPT, default_timeout=90)
    at.session_state["season"] = season
    at.session_state[TEAMS_TAB_KEY] = "Scouting"
    at.run()
    assert not at.exception, at.exception
    return at


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown) + " " + " ".join(c.value for c in at.caption)


def test_scouting_tab_shows_identity_strengths_and_beware(con):
    at = _scouting_app("2024-25")
    text = _text(at)
    assert "Identity" in text
    assert "Strengths" in text
    assert "Beware" in text
    assert "injured" in text  # the standing caveat
    assert " will " not in text.lower()


def test_scouting_tab_explains_seasons_before_scouting(con):
    at = _scouting_app("1990-91")
    assert "Scouting data starts in 2024-25" in _text(at) + " ".join(i.value for i in at.info)


def test_scouting_tab_waits_for_a_warehouse_without_the_marts(tmp_path):
    path = tmp_path / "old.duckdb"
    duckdb.connect(str(path)).close()
    with data_core.use_warehouse(path):
        at = AppTest.from_string(
            "from dashboard.views.teams.scouting import render_scouting\n"
            "import pandas as pd\n"
            "render_scouting('2025-26', pd.DataFrame({'team_name': ['A'], 'team_id': [1], 'team': ['AAA']}))\n",
            default_timeout=30,
        )
        at.run()
        assert not at.exception, at.exception
        assert any("next data refresh" in i.value for i in at.info)
