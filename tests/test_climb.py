"""The Climb: its rules (dashboard/lib/climb.py), its page, and the one-tap
Higher or Lower beside it."""

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.lib import climb, media
from dashboard.lib.data import arcade as arcade_data
from dashboard.views import arcade
from dashboard.views.arcade import climb as page
from dashboard.views.arcade import higher_lower as hl

META = (2.04, -1.1, 5.0)


def _impact(n=60):
    return pd.DataFrame(
        {
            "player_id": range(n),
            "player": [f"Player {i}" for i in range(n)],
            "gp": 70,
            "ppg": 15.0,
            "impact": np.linspace(5, -3, n),
            "usage": 1.0,
        }
    )


def _teams(n=200):
    return pd.DataFrame(
        {"season": "2000-01", "team": range(n), "net_rating": np.linspace(-14, 14, n)}
    )


def test_opponents_get_better_and_never_repeat():
    teams = climb.pick_opponents(_teams(), np.random.default_rng(3))
    nets = [t["net_rating"] for t in teams]
    assert len(teams) == climb.RUNGS and nets == sorted(nets)
    assert len({t["team"] for t in teams}) == climb.RUNGS


def test_an_offer_is_three_different_players_not_on_the_team():
    pool = pd.concat([climb.player_pool(_impact())] * 2, ignore_index=True)  # two seasons each
    labels = climb.offer(pool, {0, 1, 2}, np.random.default_rng(1))
    ids = pool["player_id"].loc[labels].tolist()
    assert len(set(ids)) == climb.OFFERS and not set(ids) & {0, 1, 2}


def test_the_bottom_of_the_pool_and_part_timers_are_never_offered():
    impact = _impact()
    impact.loc[0, "gp"] = 20
    pool = climb.player_pool(impact)
    assert 0 not in set(pool["player_id"]) and 59 not in set(pool["player_id"])


def test_a_better_player_lifts_the_team_more_and_a_ninth_never_hurts():
    pool = climb.player_pool(_impact())
    good, poor = pool.iloc[[0]], pool.iloc[[-1]]
    assert climb.team_rating(good, META) > climb.team_rating(poor, META)
    eight = climb.team_rating(pool.iloc[:8], META)
    assert climb.team_rating(pool.iloc[[*range(8), 30]], META) == pytest.approx(eight)


def test_series_odds_match_the_series_played():
    rng = np.random.default_rng(5)
    played = np.mean([climb.play_series(4.0, 0.0, rng).won for _ in range(4000)])
    assert climb.series_odds(0, 0) == pytest.approx(0.5)
    assert played == pytest.approx(climb.series_odds(4.0, 0.0), abs=0.03)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(media, "headshot_data_uri", lambda pid: None)
    monkeypatch.setattr(media, "team_logo_data_uri", lambda tid, on_dark=False: None)


def _open(tab=None) -> AppTest:
    at = AppTest.from_string(
        "from dashboard.views import arcade\narcade.render()", default_timeout=90
    )
    if tab:
        at.session_state[arcade.TAB_KEY] = tab
    at.run()
    assert not at.exception, at.exception
    return at


@pytest.fixture
def warehouse(con):
    if not arcade_data.player_impact_available() or len(arcade_data.climb_teams()) < 100:
        pytest.skip("needs the impact model's table and many seasons of teams")


@pytest.mark.full_warehouse
def test_the_arcade_opens_on_the_climb_and_a_run_plays_to_its_end(warehouse):
    at = _open()
    for played in range(1, climb.RUNGS + climb.LOSSES_ALLOWED):
        at.button(key="climb_take_0").click().run()
        assert not at.exception, at.exception
        run = at.session_state[page.RUN]
        # One tap is one series: a rung climbed or a life lost.
        assert run["rung"] + run["losses"] == played == len(run["log"])
        if page._over(run):
            break
    assert page._over(at.session_state[page.RUN])
    assert f"beat {run['rung']} of {climb.RUNGS}" in at.code[0].value
    at.button(key="climb_again").click().run()
    assert at.session_state[page.RUN]["log"] == []


def test_higher_or_lower_takes_one_tap_a_round(con):
    at = _open(arcade.HIGHER)
    first = at.session_state[hl.ROUND]
    better = hl.PICK_A if first["a"][first["stat"]] >= first["b"][first["stat"]] else hl.PICK_B
    at.button(key=better).click().run()
    assert not at.exception, at.exception
    assert at.session_state[hl.STREAK] == 1
    assert "Right!" in at.success[0].value and first["a"]["player"] in at.success[0].value
    # The next pair is already up.
    assert at.session_state[hl.ROUND] is not first
    now = at.session_state[hl.ROUND]
    worse = hl.PICK_B if now["a"][now["stat"]] >= now["b"][now["stat"]] else hl.PICK_A
    at.button(key=worse).click().run()
    assert at.session_state[hl.STREAK] == 0 and at.session_state[hl.BEST] == 1


def test_the_full_builder_waits_behind_its_switch(con):
    at = _open()
    assert not at.dataframe
    at.toggle(key=arcade.BUILDER).set_value(True).run()
    assert not at.exception, at.exception
