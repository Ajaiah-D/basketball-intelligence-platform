"""dashboard/lib/scouting.py on tiny hand-made frames: the label rules,
the rotation, weaknesses, punishers and wording."""

import pandas as pd
import pytest

from dashboard.lib import scouting as sc


def _style_rows():
    """Three teams. Team 1 defends transition badly; team 2 runs and scores
    in transition; team 3 runs but scores poorly."""
    rows = []
    for team_id, abbr, d_eff, o_freq, o_eff in [
        (1, "AAA", 10.0, 40.0, 40.0),
        (2, "BBB", 50.0, 90.0, 80.0),
        (3, "CCC", 90.0, 85.0, 20.0),
    ]:
        rows.append(dict(team_id=team_id, team_abbreviation=abbr, side="defense",
                         skill_group="play_type", skill="transition",
                         frequency=15.0, efficiency=1.1,
                         frequency_pctile=50.0, efficiency_pctile=d_eff, efficiency_rank=1))
        rows.append(dict(team_id=team_id, team_abbreviation=abbr, side="offense",
                         skill_group="play_type", skill="transition",
                         frequency=18.0, efficiency=1.15,
                         frequency_pctile=o_freq, efficiency_pctile=o_eff, efficiency_rank=1))
    return pd.DataFrame(rows)


def _skills_rows():
    return pd.DataFrame(
        [
            dict(player_id=21, player_name="B One", team_id=2, skill="transition",
                 skill_group="play_type", volume_team=80, volume=80, efficiency=1.3,
                 efficiency_pctile=90.0, sample_ok=True),
            dict(player_id=22, player_name="B Two", team_id=2, skill="transition",
                 skill_group="play_type", volume_team=60, volume=60, efficiency=1.2,
                 efficiency_pctile=70.0, sample_ok=True),
            dict(player_id=31, player_name="C One", team_id=3, skill="transition",
                 skill_group="play_type", volume_team=50, volume=50, efficiency=1.2,
                 efficiency_pctile=75.0, sample_ok=True),
            dict(player_id=32, player_name="C Bench", team_id=3, skill="transition",
                 skill_group="play_type", volume_team=30, volume=30, efficiency=1.25,
                 efficiency_pctile=80.0, sample_ok=True),
        ]
    )


def _rot():
    return pd.DataFrame(
        {"team_id": [2, 2, 3], "player_id": [21, 22, 31],
         "player_name": ["B One", "B Two", "C One"], "mpg_last10": [30.0, 25.0, 28.0]}
    )


@pytest.mark.parametrize(
    "team_pass, n, expected",
    [(True, 2, sc.REAL), (True, 3, sc.REAL), (True, 1, sc.STAR), (True, 0, sc.TEAM_LEVEL),
     (False, 2, sc.LATENT), (False, 1, sc.NONE), (False, 0, sc.NONE),
     (True, None, sc.TEAM_LEVEL), (False, None, sc.NONE)],
)
def test_label_rules(team_pass, n, expected):
    assert sc.label(team_pass, n) == expected


def test_rotation_counts_dnps_as_zero_and_keeps_only_the_current_team():
    rows = []
    # Team 1 plays 10 games; player 7 plays 20 minutes in all of them.
    for g in range(10):
        rows.append(dict(game_id=f"g{g}", game_date=pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                         player_id=7, player_name="Seven", team_id=1, minutes_played=20.0))
        # Player 8 plays only 5 of them at 25 minutes: 12.5 a game over 10.
        if g % 2 == 0:
            rows.append(dict(game_id=f"g{g}", game_date=pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                             player_id=8, player_name="Eight", team_id=1, minutes_played=25.0))
    # Player 9 played 10 games for team 1 earlier, then was traded to team 2.
    for g in range(10):
        rows.append(dict(game_id=f"g{g}", game_date=pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                         player_id=9, player_name="Nine", team_id=1, minutes_played=30.0))
    rows.append(dict(game_id="h1", game_date=pd.Timestamp("2026-11-20"),
                     player_id=9, player_name="Nine", team_id=2, minutes_played=30.0))
    rot = sc.rotation(pd.DataFrame(rows))
    team1 = set(rot[rot.team_id == 1].player_id)
    assert team1 == {7}
    assert set(rot[rot.team_id == 2].player_id) == {9}


def test_weaknesses_find_the_bad_defense():
    w = sc.weaknesses(_style_rows(), team_id=1)
    row = w[(w.skill == "transition") & (w.direction == "their_offense")]
    assert len(row) == 1
    assert row.iloc[0].our_pctile == 10.0


def test_punishers_label_by_team_check_and_rotation_personnel():
    style = _style_rows()
    w = sc.weaknesses(style, team_id=1)
    weakness = w[w.skill == "transition"].iloc[0]
    p = sc.punishers(style, _skills_rows(), _rot(), team_id=1, weakness=weakness).set_index("team_abbreviation")
    assert p.loc["BBB", "label"] == sc.REAL            # runs, scores, two capable rotation players
    assert p.loc["BBB", "capable"] == ["B One", "B Two"]
    # CCC runs a lot but scores poorly (team check fails); one capable rotation
    # player (the capable bench player is out of the rotation): no threat.
    assert p.loc["CCC", "label"] == sc.NONE
    assert p.loc["BBB", "mismatch"] == 80.0 - 10.0


def test_their_defense_direction_is_team_level_without_personnel():
    style = pd.DataFrame(
        [
            dict(team_id=1, team_abbreviation="AAA", side="offense", skill_group="play_type",
                 skill="isolation", frequency=12.0, efficiency=1.0, frequency_pctile=90.0,
                 efficiency_pctile=50.0, efficiency_rank=10),
            dict(team_id=2, team_abbreviation="BBB", side="defense", skill_group="play_type",
                 skill="isolation", frequency=8.0, efficiency=0.8, frequency_pctile=50.0,
                 efficiency_pctile=95.0, efficiency_rank=1),
        ]
    )
    w = sc.weaknesses(style, team_id=1)
    reliance = w[w.direction == "their_defense"].iloc[0]
    p = sc.punishers(style, _skills_rows().iloc[0:0], _rot(), team_id=1, weakness=reliance)
    assert p.iloc[0].label == sc.TEAM_LEVEL


def test_strengths_pick_the_top_offensive_skills():
    s = sc.strengths(_style_rows(), team_id=2, side="offense", n=1)
    assert list(s.skill) == ["transition"]


def test_carriers_are_rotation_players_by_team_volume():
    c = sc.carriers(_skills_rows(), _rot(), team_id=3, n=2)
    assert c["transition"] == ["C One"]  # the bench player isn't in the rotation


def test_early_season_and_wording():
    assert sc.is_early_season(14)
    assert not sc.is_early_season(15)
    text = sc.flag_sentence(sc.REAL, "BBB", "transition")
    assert "likely" in text.lower()
    assert " will " not in f" {text.lower()} "
