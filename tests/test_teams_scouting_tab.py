"""The Teams page's Scouting tab, rendered with AppTest against the fixture
or full warehouse (2024-25 has team scouting data), and against a warehouse
without the scouting marts."""

import re
from datetime import date, timedelta

import duckdb
import pandas as pd
from streamlit.testing.v1 import AppTest

from core.fmt import ordinal
from dashboard.lib.data import core as data_core
from dashboard.lib.data import schedule as schedule_data
from dashboard.views.teams.common import TEAMS_TAB_KEY
from dashboard.views.teams.scouting import FACTOR_NAMES, _upcoming_threats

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


LABELS = ("Real threat", "Star-dependent", "Latent", "Team-level threat")


def test_scouting_tab_has_beware_expanders_with_labelled_tables(con):
    at = _scouting_app("2024-25")
    assert len(at.expander) >= 1
    assert any("percentile" in e.label for e in at.expander)
    frames = [d.value for d in at.dataframe]
    labelled = [f for f in frames if "Label" in f.columns]
    assert any(f["Label"].isin(LABELS).any() for f in labelled)
    for f in labelled:
        assert list(f.columns) == ["Team", "Label", "Capable rotation players", "Mismatch", "Why"]
        # check only the Why column: a player can be named "Will Riley"
        for sentence in f["Why"]:
            assert " will " not in f" {sentence} ", sentence


def test_scouting_tab_expander_titles_use_ordinals(con):
    at = _scouting_app("2024-25")
    for e in at.expander:
        m = re.search(r"\((\d+)(st|nd|rd|th) percentile", e.label)
        assert m, e.label
        assert ordinal(int(m.group(1))) == m.group(1) + m.group(2), e.label
        assert (
            "relying on it" in e.label
            or "defending it" in e.label
            or e.label.startswith("Turnovers: ball security")
        ), e.label


def test_early_season_banner_appears_for_a_young_season(con):
    # Restore the real function afterwards: the module outlives the AppTest.
    script = """
from dashboard.lib.data import scouting as data
real = data.team_games_played
data.team_games_played = lambda season, team_id: 5
try:
    from dashboard.views import teams
    teams.render()
finally:
    data.team_games_played = real
"""
    at = AppTest.from_string(script, default_timeout=90)
    at.session_state["season"] = "2024-25"
    at.session_state[TEAMS_TAB_KEY] = "Scouting"
    at.run()
    assert not at.exception, at.exception
    assert any("Early season" in w.value for w in at.warning)


def _games(rows):
    return pd.DataFrame(rows, columns=["game_date", "opponent", "is_final"])


def test_upcoming_threats_only_counts_unplayed_games_in_the_window(monkeypatch):
    today = date(2026, 1, 10)
    iso = lambda d: d.isoformat()  # noqa: E731
    games = _games(
        [
            (iso(today - timedelta(days=2)), "THR", False),  # past, never marked final
            (iso(today + timedelta(days=3)), "THR", False),  # in the window
            (iso(today + timedelta(days=20)), "THR", False),  # too far out
            (iso(today + timedelta(days=4)), "THR", True),  # final
            (iso(today + timedelta(days=5)), "OTH", False),  # not a threat
            (iso(today), "THR", False),  # today counts
        ]
    )
    monkeypatch.setattr(schedule_data, "team_schedule", lambda season, team: games)
    out = _upcoming_threats("2025-26", "AAA", {"THR"}, today=today)
    assert sorted(out) == ["Jan 10 vs THR", "Jan 13 vs THR"]


def test_identity_notes_that_play_types_are_season_totals(con):
    at = _scouting_app("2024-25")
    assert any("season totals" in c.value and "no date range" in c.value for c in at.caption)


def test_strengths_name_factors_by_side(con):
    assert FACTOR_NAMES == {
        ("offense", "turnovers"): "Ball security",
        ("defense", "turnovers"): "Forcing turnovers",
        ("defense", "offensive_rebounding"): "Limiting offensive rebounds",
        ("defense", "free_throws"): "Limiting free throws",
    }
    at = _scouting_app("2024-25")
    bullets = [line for m in at.markdown for line in m.value.splitlines() if line.startswith("- ")]
    assert bullets
    # turnovers is renamed on both sides, so the bare name never shows
    assert not any(b.startswith("- Turnovers:") for b in bullets), bullets
