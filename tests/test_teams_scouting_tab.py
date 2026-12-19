"""The Teams page's Scouting tab, rendered with AppTest against the fixture
or full warehouse (2024-25 has team scouting data), and against a warehouse
without the scouting marts."""

import re
from datetime import date, timedelta

import duckdb
import pandas as pd
from streamlit.testing.v1 import AppTest

from core.fmt import ordinal
from dashboard.lib import scouting as sc
from dashboard.lib.data import core as data_core
from dashboard.lib.data import schedule as schedule_data
from dashboard.lib.scouting import league_rank
from dashboard.views.teams.common import TEAMS_TAB_KEY
from dashboard.views.teams.scouting import (
    COLLISION_CAPTION,
    NO_COLLISIONS,
    UPCOMING_DAYS,
    _upcoming_games,
    collision_line,
    detail_table,
    is_leak,
    pctile_bar,
    weakness_table,
)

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


def test_scouting_tab_shows_identity_strengths_and_weaknesses(con):
    at = _scouting_app("2024-25")
    text = _text(at)
    assert "Identity" in text
    assert "Strengths" in text
    assert "Weaknesses" in text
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


LEAK_COLUMNS = ["Struggles with", "Measured", "Your percentile", "League rank", "Who can punish it"]


def test_scouting_tab_has_one_weaknesses_table_and_no_dropdowns(con):
    at = _scouting_app("2024-25")
    assert len(at.expander) == 0
    frames = [d.value for d in at.dataframe]
    summaries = [f for f in frames if list(f.columns) == LEAK_COLUMNS]
    assert len(summaries) == 1
    assert not any("Play you lean on" in f.columns for f in frames)
    for f in summaries:
        for pct, rank in zip(f["Your percentile"], f["League rank"], strict=True):
            assert 0 <= pct <= 100, pct
            m = re.fullmatch(r"(\d+)(st|nd|rd|th) of 30", rank)
            assert m and ordinal(int(m.group(1))) + " of 30" == rank, rank
    # Nothing picked yet, so no team-by-team table.
    assert not [f for f in frames if "Label" in f.columns]


def _weak(skill, direction, pctile, shown):
    return {
        "skill": skill,
        "direction": direction,
        "our_side": "defense" if direction == "their_offense" else "offense",
        "our_pctile": pctile,
        "measured": "allow 1.20 points per play (league 1.10)",
        "shown": shown,
    }


def _shown(labels):
    return pd.DataFrame(
        {
            "team_abbreviation": [f"T{i}" for i in range(len(labels))],
            "label": labels,
            "their_eff_pctile": [90.0 - i for i in range(len(labels))],
            "capable": [["A Player", "B Player"] for _ in labels],
        }
    )


def test_weakness_table_names_ball_security_and_summarises_the_threats():
    leaks = [
        _weak("transition", "their_offense", 22.6, _shown(["Real threat", "Latent"])),
        _weak("turnovers", "their_defense", 30.0, _shown([])),
    ]
    df = weakness_table(leaks, 30)
    allow = "Allow 1.20 points per play (league 1.10)"
    assert list(df.columns) == LEAK_COLUMNS
    assert df.values.tolist() == [
        ["Defending in transition", allow, 23, "23rd of 30", "Real threat: T0 · Latent: 1 team"],
        ["Ball security", allow, 30, "21st of 30", "None right now"],
    ]


def test_league_rank_turns_a_percentile_back_into_a_place_in_the_league():
    assert league_rank(100, 30) == 1
    assert league_rank(0, 30) == 30
    assert league_rank(83, 30) == 6  # the example in the on-page key
    # Every rank survives the round trip through the mart's formula.
    for rank in range(1, 31):
        assert league_rank(100 * (1 - (rank - 1) / 29), 30) == rank


def test_pctile_bar_fills_to_the_percentile_and_names_the_rank():
    bar = pctile_bar("Transition <D>", 83.0, 30)
    assert "width:83%" in bar
    assert "<b>83rd</b> pct · 6th of 30" in bar
    assert "Transition &lt;D&gt;" in bar  # names are escaped


def test_picking_a_weak_spot_shows_who_can_punish_it_without_checkboxes(con):
    at = _scouting_app("2024-25")
    picks = [b for b in at.button_group if str(b.key).startswith("scout_leak_pick_")]
    assert len(picks) == 1
    picks[0].set_value(picks[0].options[0]).run()
    assert not at.exception, at.exception
    detail = [d.value for d in at.dataframe if "Label" in d.value.columns]
    nobody = any("No team looks likely" in m.value for m in at.markdown)
    assert len(detail) == 1 or nobody


def test_only_leaks_count_not_plays_the_team_leans_on():
    assert is_leak("their_offense", "transition")
    assert is_leak("their_defense", "turnovers")
    assert not is_leak("their_defense", "prrollman")
    assert not is_leak("their_defense", "corner_three")


def test_detail_table_lists_teams_players_and_likelihood_sentences():
    w = _weak("transition", "their_offense", 22.6, _shown(["Real threat", "Star-dependent"]))
    df = detail_table(w)
    assert list(df.columns) == [
        "Team",
        "Label",
        "Their percentile",
        "Capable rotation players",
        "Why",
    ]
    assert df["Their percentile"].tolist() == [90, 89]
    assert df["Capable rotation players"].iloc[0] == "A Player, B Player"
    for sentence in df["Why"]:
        assert " will " not in f" {sentence} ", sentence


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


def test_upcoming_games_only_counts_unplayed_games_in_the_window(monkeypatch):
    today = date(2026, 1, 10)
    iso = lambda d: d.isoformat()  # noqa: E731
    games = _games(
        [
            (iso(today - timedelta(days=2)), "THR", False),  # past, never marked final
            (iso(today + timedelta(days=3)), "THR", False),  # in the window
            (iso(today + timedelta(days=20)), "THR", False),  # too far out
            (iso(today + timedelta(days=4)), "THR", True),  # final
            (iso(today + timedelta(days=14)), "OTH", False),  # last day of the window
            (iso(today), "THR", False),  # today counts
        ]
    )
    monkeypatch.setattr(schedule_data, "team_schedule", lambda season, team: games)
    out = _upcoming_games("2025-26", "AAA", today=today)
    assert sorted(out) == [
        (date(2026, 1, 10), "THR"),
        (date(2026, 1, 13), "THR"),
        (date(2026, 1, 24), "OTH"),
    ]


def test_collision_line_shows_the_numbers_that_decided_it():
    hits = pd.DataFrame(
        [
            {
                "skill": "prballhandler",
                "their_poss_pg": 20.3,
                "their_ppp": 0.98,
                "league_off_ppp": 0.88,
                "our_allowed": 0.99,
                "league_def_ppp": 0.88,
                "their_games": 28,
                "our_games": 27,
            }
        ]
    )
    line = collision_line(date(2026, 12, 23), "MEM", hits, {"prballhandler": ["A", "B"]})
    assert line == (
        "Dec 23 vs MEM · P&R ball-handler: MEM run it 20.3 times a game at 0.98 points per "
        "possession (league 0.88); you allow 0.99 (league 0.88, +0.11). Who runs it: A, B. "
        "Through 28 and 27 games."
    )
    # no carriers in the rotation: the clause is left out
    assert "Who runs it" not in collision_line(date(2026, 12, 3), "MEM", hits, {})
    assert " will " not in line.lower()


def _one_hit(allowed, league_def):
    return pd.DataFrame(
        [
            {
                "skill": "spotup",
                "their_poss_pg": 26.0,
                "their_ppp": 1.0,
                "league_off_ppp": 0.95,
                "our_allowed": allowed,
                "league_def_ppp": league_def,
                "their_games": 80,
                "our_games": 77,
            }
        ]
    )


def test_collision_line_prints_the_defensive_gap_from_unrounded_values():
    # 0.9951 - 0.9449 = 0.0502 passes the 0.05 rule; the rounded 0.99/0.94
    # shown beside it would only be +0.05 by luck, so the gap is printed.
    line = collision_line(date(2026, 12, 23), "MIA", _one_hit(0.9951, 0.9449), {})
    assert "you allow 1.00 (league 0.94, +0.05)." in line
    # Whatever the rounded numbers look like, a passing row shows +0.05 or more.
    line = collision_line(date(2026, 12, 23), "MIA", _one_hit(0.9951, 0.9451), {})
    assert "you allow 1.00 (league 0.95, +0.05)." in line
    line = collision_line(date(2026, 12, 23), "MIA", _one_hit(0.9, 0.84), {})
    assert "you allow 0.90 (league 0.84, +0.06)." in line


def test_collision_line_prints_each_rows_own_games():
    line = collision_line(date(2026, 12, 23), "MIA", _one_hit(1.0, 0.9), {})
    assert line.endswith("Through 80 and 77 games.")


def test_collision_texts_come_from_the_constants_and_use_no_grading_words():
    assert "12+ times a game" in COLLISION_CAPTION
    assert "at least 0.05 above league" in COLLISION_CAPTION
    assert "12.0" not in COLLISION_CAPTION
    assert (
        "separate from the Weaknesses tables, which rank by league percentile" in COLLISION_CAPTION
    )
    assert f"next {UPCOMING_DAYS} days" in NO_COLLISIONS
    banned = [
        "excellent",
        "good",
        "great",
        "elite",
        "poor",
        "bad",
        "strong",
        "weak",
        "solid",
        "terrible",
        "superb",
    ]
    for text in (COLLISION_CAPTION, NO_COLLISIONS):
        words = re.findall(r"[a-z]+", text.lower())
        assert not set(banned) & set(words), text
        assert " will " not in text.lower()


# A pair with a collision in the 2024-25 data (checked against the warehouse):
# Miami run spot-up 26 times a game above league points per possession and
# Sacramento allow well above league on it.
COLLISION_US, COLLISION_THEM = "SAC", "MIA"


def test_scouting_tab_flags_an_upcoming_game_that_lines_up(con):
    script = f"""
from datetime import date, timedelta
import pandas as pd
from dashboard.lib.data import schedule as schedule_data
real = schedule_data.team_schedule
day = date.today() + timedelta(days=3)
schedule_data.team_schedule = lambda season, team: pd.DataFrame(
    {{"game_date": [day.isoformat()], "opponent": ["{COLLISION_THEM}"], "is_final": [False]}}
)
try:
    from dashboard.views import teams
    teams.render()
finally:
    schedule_data.team_schedule = real
"""
    at = AppTest.from_string(script, default_timeout=90)
    at.session_state["season"] = "2024-25"
    at.session_state[TEAMS_TAB_KEY] = "Scouting"
    at.run()
    assert not at.exception, at.exception
    pick = next(s for s in at.selectbox if s.label == "Team")
    team_name = next(n for n in pick.options if "Kings" in n)
    pick.select(team_name).run()
    assert not at.exception, at.exception
    text = _text(at)
    assert "Coming up: plays that line up against you" in text
    assert f"vs {COLLISION_THEM} · " in text
    assert f"{COLLISION_THEM} run it" in text and "points per possession (league" in text
    assert COLLISION_CAPTION in text
    assert NO_COLLISIONS not in text
    lines = [m.value for m in at.markdown if f"vs {COLLISION_THEM} · " in m.value]
    assert lines
    for line in lines:
        # a player can be named "Will ...", so skip the carriers clause
        wording = re.sub(r"Who runs it: [^.]*\.", "", line)
        assert " will " not in wording.lower(), wording


def test_scouting_tab_says_so_when_no_upcoming_game_lines_up(con):
    at = _scouting_app("2024-25")  # a finished season has no upcoming games
    assert NO_COLLISIONS in _text(at)
    assert "Coming up: plays that line up" not in _text(at)
    # The glossary's own entry is the only place the label gets a colon.
    assert "Real threat:" not in _text(at).replace("**Real threat:**", "")


def test_identity_notes_that_play_types_are_season_totals(con):
    at = _scouting_app("2024-25")
    assert any("season totals" in c.value and "no date range" in c.value for c in at.caption)


def test_strengths_name_factors_by_side(con):
    assert sc.side_name("offense", "turnovers") == "Ball security"
    assert sc.side_name("defense", "turnovers") == "Forcing turnovers"
    assert sc.side_name("offense", "cut") == "Scoring on cuts"
    assert sc.side_name("defense", "cut") == "Defending cuts"
    for names in sc.SIDE_NAMES.values():
        assert set(names) == set(sc.SKILL_NAMES)
    at = _scouting_app("2024-25")
    names = [
        n for m in at.markdown for n in re.findall(r'class="bip-pct"><span>(.*?)</span>', m.value)
    ]
    assert names
    # turnovers is renamed on both sides, so the bare name never shows
    assert "Turnovers" not in names, names
    # and a bare play type never does: it wouldn't say which side it is about
    assert not set(names) & (set(sc.SKILL_NAMES.values()) - {"Offensive rebounding"}), names
    assert any("(league " in m.value for m in at.markdown)
    assert any("How to read a percentile" in c.value for c in at.caption)


def test_identity_names_who_runs_each_play_most(con):
    at = _scouting_app("2024-25")
    frames = [d.value for d in at.dataframe]
    identity = [f for f in frames if "Runs it most" in f.columns]
    assert len(identity) == 1
    assert "League avg %" in identity[0].columns
    assert not any("Who carries it" in f.columns for f in frames)


def test_the_number_behind_a_skill_says_which_side_it_measures():
    assert (
        sc.measure_text("defense", "play_type", "cut", 1.169, 1.284)
        == "allow 1.17 points per play (league 1.28)"
    )
    assert (
        sc.measure_text("defense", "zone", "restricted_area", 61.12, 65.8)
        == "opponents make 61.1% (league 65.8%)"
    )
    assert (
        sc.measure_text("offense", "factor", "turnovers", 13.4, 13.37)
        == "13.4 turnovers per 100 plays (league 13.4)"
    )


def test_league_efficiency_is_weighted_by_possessions_where_there_are_some():
    style = pd.DataFrame(
        {
            "side": ["defense"] * 4,
            "skill": ["cut", "cut", "turnovers", "turnovers"],
            "efficiency": [1.0, 2.0, 10.0, 14.0],
            "volume": [300.0, 100.0, None, None],
        }
    )
    league = sc.league_efficiency(style)
    assert league[("defense", "cut")] == 1.25
    assert league[("defense", "turnovers")] == 12.0


def test_the_glossary_defines_every_play_type_on_the_tab(con):
    at = _scouting_app("2024-25")
    text = _text(at)
    for skill in ("isolation", "transition", "postup", "spotup", "handoff", "cut", "offscreen"):
        assert f"**{sc.SKILL_NAMES[skill]}:**" in text
    for label in LABELS:
        assert f"**{label}:**" in text
