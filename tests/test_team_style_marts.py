"""mart_team_style and mart_player_skill: one row per key, the direction of
the percentiles, and the facts a scout relies on."""

SEASON = "2024-25"


def test_team_style_has_every_team_skill_and_side(con):
    df = con.execute(
        "select side, skill_group, count(distinct team_id) teams, count(distinct skill) skills "
        "from main_marts.mart_team_style where season = ? group by 1, 2 order by 1, 2",
        [SEASON],
    ).df()
    got = {(r.side, r.skill_group): (r.teams, r.skills) for r in df.itertuples()}
    for side in ("offense", "defense"):
        assert got[(side, "play_type")] == (30, 9)
        assert got[(side, "zone")] == (30, 5)
        assert got[(side, "factor")] == (30, 3)


def test_team_style_key_is_unique(con):
    dupes = con.execute(
        "select count(*) from (select season, team_id, side, skill, count(*) n "
        "from main_marts.mart_team_style group by all having n > 1)"
    ).fetchone()[0]
    assert dupes == 0


def test_defensive_efficiency_percentile_rewards_allowing_less(con):
    df = con.execute(
        "select efficiency, efficiency_pctile from main_marts.mart_team_style "
        "where season = ? and side = 'defense' and skill = 'isolation' order by efficiency",
        [SEASON],
    ).df()
    assert df["efficiency_pctile"].iloc[0] == 100.0  # fewest PPP allowed is best
    assert df["efficiency_pctile"].iloc[-1] == 0.0


def test_offensive_turnovers_percentile_rewards_fewer_turnovers(con):
    df = con.execute(
        "select efficiency, efficiency_pctile from main_marts.mart_team_style "
        "where season = ? and side = 'offense' and skill = 'turnovers' order by efficiency",
        [SEASON],
    ).df()
    assert df["efficiency_pctile"].iloc[0] == 100.0


def test_zone_shares_add_up_per_team_side(con):
    df = con.execute(
        "select team_id, side, sum(frequency) total from main_marts.mart_team_style "
        "where season = ? and skill_group = 'zone' group by 1, 2",
        [SEASON],
    ).df()
    assert (df["total"] - 100).abs().max() < 0.5


def test_player_skill_percentiles_only_on_real_samples(con):
    bad = con.execute(
        "select count(*) from main_marts.mart_player_skill "
        "where (not sample_ok and efficiency_pctile is not null) "
        "   or (sample_ok and efficiency_pctile is null)"
    ).fetchone()[0]
    assert bad == 0


def test_player_skill_play_type_samples_need_25_possessions(con):
    low = con.execute(
        "select count(*) from main_marts.mart_player_skill "
        "where skill_group = 'play_type' and sample_ok and volume < 25"
    ).fetchone()[0]
    assert low == 0


def test_a_traded_player_has_a_row_per_team(con):
    n_teams = con.execute(
        "select count(distinct team_id) from main_marts.mart_player_skill "
        "where season = ? and player_name = 'Zach LaVine' and skill = 'isolation'",
        [SEASON],
    ).fetchone()[0]
    assert n_teams == 2  # CHI then SAC in 2024-25


def test_factor_frequency_percentile_matches_efficiency_percentile(con):
    bad = con.execute(
        "select count(*) from main_marts.mart_team_style "
        "where skill_group = 'factor' "
        "and frequency_pctile is distinct from efficiency_pctile"
    ).fetchone()[0]
    assert bad == 0


def test_defensive_turnovers_percentile_rewards_forcing_more(con):
    df = con.execute(
        "select efficiency, efficiency_pctile from main_marts.mart_team_style "
        "where season = ? and side = 'defense' and skill = 'turnovers' "
        "order by efficiency desc",
        [SEASON],
    ).df()
    # The highest opponent turnover rate is the best defense at forcing them.
    assert df["efficiency_pctile"].iloc[0] == 100.0
    assert df["efficiency_pctile"].iloc[-1] == 0.0


def test_team_style_play_types_carry_volume_and_games_played(con):
    df = con.execute(
        "select volume, games, skill_group from main_marts.mart_team_style "
        "where skill_group = 'play_type'"
    ).df()
    assert len(df)
    assert df["volume"].notna().all() and (df["volume"] > 0).all()
    assert df["games"].notna().all()
    assert df["games"].between(1, 82).all()


def test_team_style_volume_is_null_for_factors_and_games_is_set_everywhere(con):
    bad = con.execute(
        "select count(*) from main_marts.mart_team_style "
        "where (skill_group = 'factor' and volume is not null) "
        "   or (skill_group = 'zone' and volume is null) "
        "   or games is null"
    ).fetchone()[0]
    assert bad == 0


def test_team_style_play_type_games_are_the_nbas_own_gp(con):
    # Per-game possessions divide by the games the team appears in for the
    # play type (raw GP), which can be fewer than its game log count.
    df = con.execute(
        "select m.season, m.team_id, m.side, m.skill, m.games, "
        '       cast(r."GP" as integer) as raw_gp '
        "from main_marts.mart_team_style m "
        "join raw.team_play_types r "
        "  on cast(r.season as varchar) = m.season "
        ' and cast(r."TEAM_ID" as bigint) = m.team_id '
        ' and cast(r."SIDE" as varchar) = m.side '
        ' and lower(cast(r."PLAY_TYPE" as varchar)) = m.skill '
        "where m.skill_group = 'play_type'"
    ).df()
    assert len(df)
    assert (df["games"] == df["raw_gp"]).all()
