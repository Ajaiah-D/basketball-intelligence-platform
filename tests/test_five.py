"""Starting Five: its rules (dashboard/lib/five.py), its page, and the one-tap
Higher or Lower beside it."""

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.lib import five, media, sim
from dashboard.lib.data import arcade as arcade_data
from dashboard.views import arcade
from dashboard.views.arcade import five as page
from dashboard.views.arcade import higher_lower as hl

MODEL = five.Model(
    base=22.0,
    weights=np.array([1.8, -5.0, 1.5]),
    low=np.array([-6.0, 4.7, -1.5]),
    high=np.array([9.0, 5.6, 1.5]),
    mean=np.array([1.4, 5.1, 0.0]),
)
LEAGUE = np.linspace(-8, 8, 30)


def _players(n=60):
    return pd.DataFrame(
        {
            "player_id": range(n),
            "player": [f"Player {i}" for i in range(n)],
            "gp": 70,
            "ppg": 15.0,
            "impact": np.linspace(5, -3, n),
            "usage": 1.0,
            "rebounding": 0.0,
            "position": ["G", "F", "C", "G-F"] * (n // 4),
        }
    )


def test_pools_hold_each_position_without_the_weakest_or_part_timers():
    players = _players()
    players.loc[0, "gp"] = 20
    pools = five.position_pools(players)
    assert set(pools) == {"G", "F", "C"}
    assert pools["G"]["position"].isin(["G", "G-F"]).all()
    assert 0 not in set(pools["G"]["player_id"]) and 58 not in set(pools["C"]["player_id"])


def test_an_offer_is_three_different_players_not_on_the_team():
    pool = pd.concat([_players()] * 2, ignore_index=True)  # two seasons each
    ids = pool["player_id"].loc[five.offer(pool, {0, 1, 2}, np.random.default_rng(1))].tolist()
    assert len(set(ids)) == five.OFFERS and not set(ids) & {0, 1, 2}


def _wins(*starters):
    return five.expected_wins(five.rating(five.profile(list(starters)), MODEL), LEAGUE)


def test_talent_and_rebounding_win_and_five_ball_handlers_cost():
    average = _wins(*[five.AVERAGE] * 5)
    assert _wins(*[(3.0, 0.95, 0.0)] * 5) > average + 10
    assert _wins(*[(0.0, 0.95, 0.4)] * 5) > average
    assert _wins(*[(0.0, 1.2, 0.0)] * 5) < average


def test_fit_stops_at_the_most_extreme_real_team():
    heavy, heavier = [five.rating(np.array([2.0, use, 0.0]), MODEL) for use in (5.6, 7.0)]
    assert heavy == heavier


def test_the_model_recovers_how_teams_were_made():
    rng = np.random.default_rng(3)
    teams = pd.DataFrame(rng.normal(size=(200, 3)), columns=list(five.PARTS))
    teams["net_rating"] = 1 + 2 * teams["talent"] - teams["ball_use"] + 0.5 * teams["rebounding"]
    model = five.lineup_model(teams)
    assert model.base == pytest.approx(1) and model.weights == pytest.approx([2, -1, 0.5])
    twin = five.similar_teams(teams, teams.loc[7, list(five.PARTS)].to_numpy(dtype=float), model)
    assert twin.index[0] == 7 and len(twin) == five.SIMILAR


def test_review_values_each_pick_and_names_a_better_one_passed_over():
    players = _players()
    picks = [40, 1, 2, 3, 4]
    offers = [[40, 10, 50], [1, 41, 51], [2, 42, 52], [3, 43, 53], [4, 44, 54]]
    first, second, *_ = five.review(players, picks, offers, LEAGUE, MODEL)
    assert first.better == "Player 10" and first.better_by > 0
    assert second.better is None and second.wins > first.wins


def test_closest_team_prefers_the_same_record_and_the_stronger_team():
    teams = pd.DataFrame(
        {
            "team": ["A", "B", "C"],
            "wins": [60, 60, 50],
            "losses": [22, 22, 0],
            "net_rating": [5.0, 9.0, 12.0],
        }
    )
    assert five.closest_team(teams, 60)["team"] == "B"
    assert five.closest_team(teams, 48)["team"] == "B"  # C never played 82


def test_a_pick_is_described_as_adding_or_costing_wins():
    assert page._worth(1) == "adds 1 win to an average team"
    assert page._worth(-6) == "costs an average team 6 wins"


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


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


@pytest.mark.full_warehouse
def test_real_teams_reward_talent_and_rebounding_and_punish_ball_use(con):
    teams = arcade_data.lineup_teams()
    talent, ball_use, rebounding = five.lineup_model(teams).weights
    assert talent > 0 and rebounding > 0 and ball_use < 0
    assert not teams.duplicated(["season", "team_id"]).any()


@pytest.mark.full_warehouse
def test_five_taps_make_a_team_and_only_then_a_record(con):
    assert arcade_data.five_available()
    at = _open()
    for spot, (_, name) in enumerate(five.SPOTS):
        assert f"Pick your {name.lower()}" in _text(at)
        assert "bip-five-record" not in _text(at)  # no score before the team is whole
        at.button(key="five_take_0").click().run()
        assert not at.exception, at.exception
        assert len(at.session_state[page.GAME]["picks"]) == spot + 1
    wins = at.session_state[page.GAME]["wins"]
    assert f"{wins}-{sim.SEASON_GAMES - wins}" in _text(at)
    assert _text(at).count("average team") == 5
    at.button(key="five_again").click().run()
    assert at.session_state[page.GAME]["picks"] == []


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
