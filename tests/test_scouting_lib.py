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
        rows.append(
            {
                "team_id": team_id,
                "team_abbreviation": abbr,
                "side": "defense",
                "skill_group": "play_type",
                "skill": "transition",
                "frequency": 15.0,
                "efficiency": 1.1,
                "frequency_pctile": 50.0,
                "efficiency_pctile": d_eff,
                "efficiency_rank": 1,
            }
        )
        rows.append(
            {
                "team_id": team_id,
                "team_abbreviation": abbr,
                "side": "offense",
                "skill_group": "play_type",
                "skill": "transition",
                "frequency": 18.0,
                "efficiency": 1.15,
                "frequency_pctile": o_freq,
                "efficiency_pctile": o_eff,
                "efficiency_rank": 1,
            }
        )
    return pd.DataFrame(rows)


def _skills_rows():
    return pd.DataFrame(
        [
            {
                "player_id": 21,
                "player_name": "B One",
                "team_id": 2,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 80,
                "volume": 80,
                "efficiency": 1.3,
                "efficiency_pctile": 90.0,
                "sample_ok": True,
            },
            {
                "player_id": 22,
                "player_name": "B Two",
                "team_id": 2,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 60,
                "volume": 60,
                "efficiency": 1.2,
                "efficiency_pctile": 70.0,
                "sample_ok": True,
            },
            {
                "player_id": 31,
                "player_name": "C One",
                "team_id": 3,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 50,
                "volume": 50,
                "efficiency": 1.2,
                "efficiency_pctile": 75.0,
                "sample_ok": True,
            },
            {
                "player_id": 32,
                "player_name": "C Bench",
                "team_id": 3,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 30,
                "volume": 30,
                "efficiency": 1.25,
                "efficiency_pctile": 80.0,
                "sample_ok": True,
            },
        ]
    )


def _rot():
    return pd.DataFrame(
        {
            "team_id": [2, 2, 3],
            "player_id": [21, 22, 31],
            "player_name": ["B One", "B Two", "C One"],
            "mpg_last10": [30.0, 25.0, 28.0],
        }
    )


@pytest.mark.parametrize(
    "team_pass, n, expected",
    [
        (True, 2, sc.REAL),
        (True, 3, sc.REAL),
        (True, 1, sc.STAR),
        (True, 0, sc.TEAM_LEVEL),
        (False, 2, sc.LATENT),
        (False, 1, sc.NONE),
        (False, 0, sc.NONE),
        (True, None, sc.TEAM_LEVEL),
        (False, None, sc.NONE),
    ],
)
def test_label_rules(team_pass, n, expected):
    assert sc.label(team_pass, n) == expected


def test_rotation_counts_dnps_as_zero_and_keeps_only_the_current_team():
    rows = []
    # Team 1 plays 10 games; player 7 plays 20 minutes in all of them.
    for g in range(10):
        rows.append(
            {
                "game_id": f"g{g}",
                "game_date": pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                "player_id": 7,
                "player_name": "Seven",
                "team_id": 1,
                "minutes_played": 20.0,
            }
        )
        # Player 8 plays only 5 of them at 25 minutes: 12.5 a game over 10.
        if g % 2 == 0:
            rows.append(
                {
                    "game_id": f"g{g}",
                    "game_date": pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                    "player_id": 8,
                    "player_name": "Eight",
                    "team_id": 1,
                    "minutes_played": 25.0,
                }
            )
    # Player 9 played 10 games for team 1 earlier, then was traded to team 2.
    for g in range(10):
        rows.append(
            {
                "game_id": f"g{g}",
                "game_date": pd.Timestamp("2026-11-01") + pd.Timedelta(days=g),
                "player_id": 9,
                "player_name": "Nine",
                "team_id": 1,
                "minutes_played": 30.0,
            }
        )
    rows.append(
        {
            "game_id": "h1",
            "game_date": pd.Timestamp("2026-11-20"),
            "player_id": 9,
            "player_name": "Nine",
            "team_id": 2,
            "minutes_played": 30.0,
        }
    )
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
    p = sc.punishers(style, _skills_rows(), _rot(), team_id=1, weakness=weakness).set_index(
        "team_abbreviation"
    )
    assert p.loc["BBB", "label"] == sc.REAL  # runs, scores, two capable rotation players
    assert p.loc["BBB", "capable"] == ["B One", "B Two"]
    # CCC runs a lot but scores poorly (team check fails); one capable rotation
    # player (the capable bench player is out of the rotation): no threat.
    assert p.loc["CCC", "label"] == sc.NONE
    assert p.loc["BBB", "mismatch"] == 80.0 - 10.0


def test_their_defense_direction_is_team_level_without_personnel():
    style = pd.DataFrame(
        [
            {
                "team_id": 1,
                "team_abbreviation": "AAA",
                "side": "offense",
                "skill_group": "play_type",
                "skill": "isolation",
                "frequency": 12.0,
                "efficiency": 1.0,
                "frequency_pctile": 90.0,
                "efficiency_pctile": 50.0,
                "efficiency_rank": 10,
            },
            {
                "team_id": 2,
                "team_abbreviation": "BBB",
                "side": "defense",
                "skill_group": "play_type",
                "skill": "isolation",
                "frequency": 8.0,
                "efficiency": 0.8,
                "frequency_pctile": 50.0,
                "efficiency_pctile": 95.0,
                "efficiency_rank": 1,
            },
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


# ---- fix pass: mismatch direction, trade-ins, turnover wording, empties ----

WEAKNESS_COLS = [
    "direction",
    "skill_group",
    "skill",
    "our_side",
    "their_side",
    "our_pctile",
    "our_value",
    "exposure",
]
PUNISHER_COLS = [
    "team_id",
    "team_abbreviation",
    "label",
    "mismatch",
    "their_freq_pctile",
    "their_eff_pctile",
    "capable",
]
ROTATION_COLS = ["team_id", "player_id", "player_name", "mpg_last10"]
STYLE_COLS = [
    "team_id",
    "team_abbreviation",
    "side",
    "skill_group",
    "skill",
    "frequency",
    "efficiency",
    "frequency_pctile",
    "efficiency_pctile",
    "efficiency_rank",
]


def _style_row(team_id, abbr, side, skill, eff_pctile, freq_pctile=50.0, group="play_type"):
    return {
        "team_id": team_id,
        "team_abbreviation": abbr,
        "side": side,
        "skill_group": group,
        "skill": skill,
        "frequency": 10.0,
        "efficiency": 1.0,
        "frequency_pctile": freq_pctile,
        "efficiency_pctile": eff_pctile,
        "efficiency_rank": 1,
    }


def _game(game_no, player_id, name, team_id, minutes):
    return {
        "game_id": f"t{team_id}g{game_no}",
        "game_date": pd.Timestamp("2026-11-01") + pd.Timedelta(days=game_no),
        "player_id": player_id,
        "player_name": name,
        "team_id": team_id,
        "minutes_played": minutes,
    }


def test_offensive_turnovers_mismatch_is_bigger_for_the_worse_ball_security():
    style = pd.DataFrame(
        [
            _style_row(1, "AAA", "offense", "turnovers", 5.0, group="factor"),
            _style_row(4, "DDD", "offense", "turnovers", 30.0, group="factor"),
            _style_row(2, "BBB", "defense", "turnovers", 80.0, group="factor"),
        ]
    )
    skills = _skills_rows().iloc[0:0]
    mismatches = {}
    for tid in (1, 4):
        w = sc.weaknesses(style, team_id=tid)
        weak = w[w.skill == "turnovers"].iloc[0]
        p = sc.punishers(style, skills, _rot(), team_id=tid, weakness=weak)
        mismatches[tid] = p[p.team_abbreviation == "BBB"].iloc[0].mismatch
    assert mismatches[1] == 75.0  # 80 + (100 - 5) - 100
    assert mismatches[4] == 50.0  # 80 + (100 - 30) - 100
    assert mismatches[1] > mismatches[4]


def test_weaknesses_drop_defense_turnovers_keep_offense_turnovers_and_sort_by_exposure():
    style = pd.DataFrame(
        [
            _style_row(1, "AAA", "defense", "transition", 10.0),  # exposure 90
            _style_row(1, "AAA", "defense", "turnovers", 10.0, group="factor"),  # dropped
            _style_row(1, "AAA", "offense", "turnovers", 20.0, group="factor"),  # exposure 80
            _style_row(1, "AAA", "offense", "isolation", 50.0, freq_pctile=70.0),  # exposure 70
            _style_row(1, "AAA", "offense", "postup", 50.0, freq_pctile=50.0),  # not a reliance
        ]
    )
    w = sc.weaknesses(style, team_id=1)
    assert not ((w.skill == "turnovers") & (w.direction == "their_offense")).any()
    assert list(w.skill) == ["transition", "turnovers", "isolation"]
    assert list(w.exposure) == [90.0, 80.0, 70.0]
    assert w.iloc[1].direction == "their_defense"
    # The threshold is inclusive at 35 and excludes above it.
    edge = pd.DataFrame(
        [
            _style_row(1, "AAA", "offense", "turnovers", 35.0, group="factor"),
        ]
    )
    assert len(sc.weaknesses(edge, team_id=1)) == 1
    edge["efficiency_pctile"] = 36.0
    assert sc.weaknesses(edge, team_id=1).empty


def test_rotation_includes_a_player_traded_in_for_the_last_games_of_the_window():
    rows = []
    for g in range(10):
        rows.append(_game(g, 1, "Old Hand", 1, 25.0))
        rows.append(_game(g, 2, "Team Two Guy", 2, 25.0))
    for g in range(7):
        rows.append(_game(g, 9, "Traded", 1, 30.0))  # team 1 for the first 7
    for g in range(7, 10):
        rows.append(_game(g, 9, "Traded", 2, 30.0))  # team 2 for the last 3
    rot = sc.rotation(pd.DataFrame(rows))
    assert 9 in set(rot[rot.team_id == 2].player_id)
    assert 9 not in set(rot[rot.team_id == 1].player_id)
    mpg = rot[(rot.team_id == 2) & (rot.player_id == 9)].iloc[0].mpg_last10
    assert mpg == 30.0  # divided by the 3 games since arriving, not 10


def test_rotation_divides_by_games_played_when_a_team_has_fewer_than_ten():
    rows = []
    for g in range(4):
        rows.append(_game(g, 1, "Steady", 1, 20.0))
    for g in range(2):
        rows.append(_game(g, 2, "Part Time", 1, 28.0))  # 56 min over 4 games = 14
    rot = sc.rotation(pd.DataFrame(rows))
    assert list(rot.player_id) == [1]
    assert rot.iloc[0].mpg_last10 == 20.0


def test_rotation_lists_a_player_once_even_when_his_name_is_spelled_differently():
    rows = []
    for g in range(10):
        name = "J. Smith" if g < 5 else "Jaylen Smith"
        rows.append(_game(g, 5, name, 1, 20.0))
    rot = sc.rotation(pd.DataFrame(rows))
    assert len(rot) == 1
    assert rot.iloc[0].player_name == "Jaylen Smith"


def test_punishers_produce_star_dependent_and_latent():
    style = _style_rows()
    skills = pd.DataFrame(
        [
            {
                "player_id": 21,
                "player_name": "B One",
                "team_id": 2,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 80,
                "volume": 80,
                "efficiency": 1.3,
                "efficiency_pctile": 90.0,
                "sample_ok": True,
            },
            {
                "player_id": 22,
                "player_name": "B Two",
                "team_id": 2,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 60,
                "volume": 60,
                "efficiency": 1.0,
                "efficiency_pctile": 50.0,
                "sample_ok": True,
            },  # not capable
            {
                "player_id": 31,
                "player_name": "C One",
                "team_id": 3,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 50,
                "volume": 50,
                "efficiency": 1.2,
                "efficiency_pctile": 75.0,
                "sample_ok": True,
            },
            {
                "player_id": 32,
                "player_name": "C Two",
                "team_id": 3,
                "skill": "transition",
                "skill_group": "play_type",
                "volume_team": 40,
                "volume": 40,
                "efficiency": 1.25,
                "efficiency_pctile": 80.0,
                "sample_ok": True,
            },
        ]
    )
    rot = pd.DataFrame(
        {
            "team_id": [2, 2, 3, 3],
            "player_id": [21, 22, 31, 32],
            "player_name": ["B One", "B Two", "C One", "C Two"],
            "mpg_last10": [30.0, 25.0, 28.0, 20.0],
        }
    )
    weak = sc.weaknesses(style, team_id=1)
    weak = weak[weak.skill == "transition"].iloc[0]
    p = sc.punishers(style, skills, rot, team_id=1, weakness=weak).set_index("team_abbreviation")
    assert p.loc["BBB", "label"] == sc.STAR  # team check passes, 1 capable
    assert p.loc["CCC", "label"] == sc.LATENT  # team check fails, 2 capable


def test_empty_frames_return_the_documented_columns_without_error():
    assert (
        list(
            sc.rotation(
                pd.DataFrame(
                    columns=[
                        "game_id",
                        "game_date",
                        "player_id",
                        "player_name",
                        "team_id",
                        "minutes_played",
                    ]
                )
            ).columns
        )
        == ROTATION_COLS
    )
    w = sc.weaknesses(pd.DataFrame(columns=STYLE_COLS), team_id=1)
    assert w.empty and list(w.columns) == WEAKNESS_COLS
    style = pd.DataFrame([_style_row(1, "AAA", "defense", "transition", 10.0)])
    weak = sc.weaknesses(style, team_id=1).iloc[0]
    p = sc.punishers(style, _skills_rows(), _rot(), team_id=1, weakness=weak)
    assert p.empty and list(p.columns) == PUNISHER_COLS


@pytest.mark.parametrize("skill", ["transition", "turnovers"])
def test_every_flag_sentence_avoids_will_and_latent_avoids_rarely(skill):
    for lab in (sc.REAL, sc.STAR, sc.LATENT, sc.TEAM_LEVEL, sc.NONE):
        text = sc.flag_sentence(lab, "BBB", skill)
        assert " will " not in f" {text.lower()} ", text
    assert "rarely" not in sc.flag_sentence(sc.LATENT, "BBB", skill).lower()
    if skill == "turnovers":
        assert "force" in sc.flag_sentence(sc.REAL, "BBB", skill)
        assert "force" in sc.flag_sentence(sc.NONE, "BBB", skill)


def test_flag_sentence_keeps_skill_name_casing():
    for lab in (sc.REAL, sc.STAR, sc.LATENT, sc.TEAM_LEVEL, sc.NONE):
        assert "P&R roll man" in sc.flag_sentence(lab, "BBB", "prrollman"), lab


def test_team_level_sentence_without_player_data_does_not_claim_no_player_stands_out():
    text = sc.flag_sentence(sc.TEAM_LEVEL, "BBB", "transition", has_players=False)
    assert text == "BBB is likely to take Transition away as a team defense."
    assert "standing out" not in text
    assert " will " not in f" {text.lower()} "


def test_team_level_sentence_with_player_data_keeps_the_no_single_player_wording():
    assert "no single player standing out" in sc.flag_sentence(sc.TEAM_LEVEL, "BBB", "transition")
    assert "no single player standing out" in sc.flag_sentence(sc.TEAM_LEVEL, "BBB", "turnovers")


def test_has_players_false_keeps_skill_name_casing():
    text = sc.flag_sentence(sc.TEAM_LEVEL, "BBB", "prrollman", has_players=False)
    assert "P&R roll man" in text


# --- game_collisions: observed numbers only -------------------------------

COLLISION_COLS = [
    "skill",
    "their_poss_pg",
    "their_ppp",
    "league_off_ppp",
    "our_allowed",
    "league_def_ppp",
    "their_games",
    "our_games",
]

US, THEM = 1, 2


def _vol_row(team_id, side, skill, volume, games, efficiency, group="play_type"):
    return {
        "team_id": team_id,
        "side": side,
        "skill_group": group,
        "skill": skill,
        "volume": volume,
        "games": games,
        "efficiency": efficiency,
    }


def _collision_frame(
    skill="transition",
    them_volume=600.0,
    them_ppp=1.0,
    others_off=0.8,
    us_allowed=1.0,
    others_def=0.9,
):
    """Four teams. THEM (id 2) runs `skill` 30 games in; US (id 1) has played
    28. Every other offense row is 300 possessions, so the league numbers are
    easy to work out: with the defaults league offense is
    (270 + 600 + 240 + 240) / 1500 = 0.90 and league defense is
    (1.0 + 0.9 * 3) / 4 = 0.925."""
    rows = [
        _vol_row(US, "offense", skill, 300.0, 28, 0.9),
        _vol_row(THEM, "offense", skill, them_volume, 30, them_ppp),
        _vol_row(3, "offense", skill, 300.0, 30, others_off),
        _vol_row(4, "offense", skill, 300.0, 30, others_off),
        _vol_row(US, "defense", skill, 300.0, 28, us_allowed),
        _vol_row(THEM, "defense", skill, 300.0, 30, others_def),
        _vol_row(3, "defense", skill, 300.0, 30, others_def),
        _vol_row(4, "defense", skill, 300.0, 30, others_def),
    ]
    return pd.DataFrame(rows)


def test_game_collisions_flags_a_pair_meeting_all_three_conditions():
    out = sc.game_collisions(_collision_frame(), US, THEM)
    assert list(out.columns) == COLLISION_COLS
    assert len(out) == 1
    r = out.iloc[0]
    assert r["skill"] == "transition"
    assert r["their_poss_pg"] == pytest.approx(20.0)
    assert r["their_ppp"] == pytest.approx(1.0)
    assert r["league_off_ppp"] == pytest.approx(0.9)
    assert r["our_allowed"] == pytest.approx(1.0)
    assert r["league_def_ppp"] == pytest.approx(0.925)
    assert r["their_games"] == 30
    assert r["our_games"] == 28


def test_possessions_a_game_use_the_play_type_rows_own_games():
    # 300 possessions over the 25 games THEM appears in for the play type is
    # 12.0 a game (in); over a 30-game season it would be 10.0 (out).
    frame = _collision_frame(them_volume=300.0)
    frame.loc[(frame["team_id"] == THEM) & (frame["side"] == "offense"), "games"] = 25
    out = sc.game_collisions(frame, US, THEM)
    assert out["their_poss_pg"].tolist() == [12.0]
    assert out["their_games"].tolist() == [25]
    assert out["our_games"].tolist() == [28]


def test_collision_constants_are_the_approved_ones():
    assert sc.COLLISION_MIN_POSS_PG == 12.0
    assert sc.COLLISION_LEAK_MIN == 0.05


def test_game_collisions_needs_twelve_possessions_a_game():
    # 357 / 30 = 11.9 a game: out. 360 / 30 = 12.0 exactly: in.
    assert sc.game_collisions(_collision_frame(them_volume=357.0), US, THEM).empty
    out = sc.game_collisions(_collision_frame(them_volume=360.0), US, THEM)
    assert out["their_poss_pg"].tolist() == [12.0]


def test_game_collisions_needs_their_ppp_at_or_above_league():
    # League offense is (270 + 570 + 360 + 360) / 1500 = 1.04; they score 0.95.
    below = _collision_frame(them_ppp=0.95, others_off=1.2)
    assert sc.game_collisions(below, US, THEM).empty
    # Equal to the league average counts (>=): one team of equal rows.
    level = _collision_frame(them_ppp=0.9, others_off=0.9)
    assert len(sc.game_collisions(level, US, THEM)) == 1


def test_game_collisions_needs_us_to_leak_at_least_five_hundredths():
    # us 0.952 against league (0.952 + 2.7) / 4 = 0.913: only +0.039.
    assert sc.game_collisions(_collision_frame(us_allowed=0.952), US, THEM).empty
    # us 0.97 against (0.97 + 2.7) / 4 = 0.9175: +0.0525.
    assert len(sc.game_collisions(_collision_frame(us_allowed=0.97), US, THEM)) == 1


def test_league_offense_is_possession_weighted_not_a_simple_mean():
    # One heavy team at 1.05 and light ones: the simple mean of the four
    # offense rows is 0.875, which THEM's 0.95 beats; the possession-weighted
    # average is 3942 / 3960 = 0.9955, which it does not.
    rows = [
        _vol_row(US, "offense", "transition", 300.0, 30, 0.8),
        _vol_row(THEM, "offense", "transition", 360.0, 30, 0.95),
        _vol_row(3, "offense", "transition", 3000.0, 30, 1.05),
        _vol_row(4, "offense", "transition", 300.0, 30, 0.7),
        _vol_row(US, "defense", "transition", 300.0, 30, 1.2),
        _vol_row(THEM, "defense", "transition", 300.0, 30, 0.9),
        _vol_row(3, "defense", "transition", 300.0, 30, 0.9),
        _vol_row(4, "defense", "transition", 300.0, 30, 0.9),
    ]
    assert sc.game_collisions(pd.DataFrame(rows), US, THEM).empty


def test_league_defense_is_possession_weighted_not_a_simple_mean():
    # Allowed 0.96. Simple mean of the four defense rows is 0.89 (+0.05 = 0.94,
    # which 0.96 clears); weighted it is 3768 / 3900 = 0.9662 (0.96 does not).
    rows = [
        _vol_row(US, "offense", "transition", 300.0, 30, 0.9),
        _vol_row(THEM, "offense", "transition", 600.0, 30, 1.1),
        _vol_row(3, "offense", "transition", 300.0, 30, 0.9),
        _vol_row(4, "offense", "transition", 300.0, 30, 0.9),
        _vol_row(US, "defense", "transition", 300.0, 30, 0.96),
        _vol_row(THEM, "defense", "transition", 300.0, 30, 0.9),
        _vol_row(3, "defense", "transition", 3000.0, 30, 1.0),
        _vol_row(4, "defense", "transition", 300.0, 30, 0.7),
    ]
    assert sc.game_collisions(pd.DataFrame(rows), US, THEM).empty


def test_game_collisions_is_empty_with_the_columns_when_nothing_lines_up():
    out = sc.game_collisions(_collision_frame(them_volume=100.0), US, THEM)
    assert out.empty
    assert list(out.columns) == COLLISION_COLS
    # Teams missing from the frame, and an empty frame, are not errors.
    assert list(sc.game_collisions(_collision_frame(), US, 99).columns) == COLLISION_COLS
    assert sc.game_collisions(_collision_frame(), 98, THEM).empty
    empty = sc.game_collisions(pd.DataFrame(columns=list(_collision_frame().columns)), US, THEM)
    assert empty.empty and list(empty.columns) == COLLISION_COLS


def test_game_collisions_looks_at_play_types_only():
    zone = _collision_frame(skill="mid_range")
    zone["skill_group"] = "zone"
    assert sc.game_collisions(zone, US, THEM).empty


def test_game_collisions_sorts_by_their_possessions_a_game_descending():
    frame = pd.concat(
        [
            _collision_frame(skill="isolation", them_volume=450.0),  # 15.0 a game
            _collision_frame(skill="transition", them_volume=600.0),  # 20.0
            _collision_frame(skill="cut", them_volume=390.0),  # 13.0
            _collision_frame(skill="spotup", them_volume=300.0),  # 10.0: out
        ],
        ignore_index=True,
    )
    out = sc.game_collisions(frame, US, THEM)
    assert out["skill"].tolist() == ["transition", "isolation", "cut"]
    assert out["their_poss_pg"].tolist() == [20.0, 15.0, 13.0]


def _day_games(home_id=US, away_id=THEM):
    return pd.DataFrame(
        {
            "game_id": ["g1"],
            "home": ["USA"],
            "away": ["THM"],
            "home_id": [home_id],
            "away_id": [away_id],
        }
    )


def test_slate_flags_look_both_ways_and_name_attacker_and_defender():
    out = sc.slate_flags(_collision_frame(), _day_games())
    assert list(out.columns) == sc.SLATE_COLUMNS
    # THEM's offense lines up on US's defense; US run it too rarely the other way.
    assert out[["game_id", "attacker", "defender", "skill"]].values.tolist() == [
        ["g1", "THM", "USA", "transition"]
    ]


def test_slate_flags_skip_games_whose_teams_are_not_known_yet():
    out = sc.slate_flags(_collision_frame(), _day_games(home_id=float("nan")))
    assert out.empty
    assert list(out.columns) == sc.SLATE_COLUMNS


def test_slate_line_shows_the_numbers_that_decided_it():
    r = sc.slate_flags(_collision_frame(), _day_games()).iloc[0]
    line = sc.slate_line(r)
    assert line == (
        "THM Transition: 20.0 a game at 1.00 points per possession (league 0.90) · "
        "USA allow 1.00 (league 0.93)"
    )
    assert " will " not in line.lower()


def test_threat_summary_groups_by_label_and_counts_latent_teams():
    shown = pd.DataFrame(
        {
            "team_abbreviation": ["DEN", "OKC", "MEM", "LAL", "BOS"],
            "label": [sc.REAL, sc.REAL, sc.STAR, sc.LATENT, sc.LATENT],
        }
    )
    assert sc.threat_summary(shown) == (
        "Real threat: DEN, OKC · Star-dependent: MEM · Latent: 2 teams"
    )
    assert sc.threat_summary(shown, latent_names=2).endswith("Latent: LAL, BOS")
    assert sc.threat_summary(shown.iloc[0:0]) == "None right now"
