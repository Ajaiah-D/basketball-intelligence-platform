"""Fouls drawn: stg_player_base (the NBA's base stats, 2005-06 on) and
mart_player_scoring.fouls_drawn_per_36. The dbt test
assert_player_fouls_drawn checks the ranges and nulls for every row; these
check the rate against the raw answer it comes from.

A warehouse published before fouls drawn has neither, so these skip there
(locally only: the CI fixture warehouse is built with them)."""

import pytest

SEASON = "2024-25"  # in the CI fixtures too


@pytest.fixture
def scoring(con):
    has = con.execute(
        """
        select count(*) from information_schema.columns
        where table_schema = 'main_marts' and table_name = 'mart_player_scoring'
          and column_name = 'fouls_drawn_per_36'
        """
    ).fetchone()[0]
    if not has:
        pytest.skip("warehouse published before fouls_drawn_per_36")
    return con


def test_fouls_drawn_per_36_is_36_times_pfd_over_minutes(scoring):
    rows = scoring.execute(
        """
        select b."PFD" as pfd, b."MIN" as minutes, s.fouls_drawn_per_36
        from raw.player_base b
        join main_marts.mart_player_scoring s
          on s.season = b.season and s.player_id = b."PLAYER_ID"
        where b.season = ? and b."MIN" >= 100
        """,
        [SEASON],
    ).df()
    assert len(rows) > 300
    expected = (36 * rows["pfd"] / rows["minutes"]).round(2)
    assert (rows["fouls_drawn_per_36"] - expected).abs().max() < 1e-9


def test_under_100_minutes_has_no_rate(scoring):
    rows = scoring.execute(
        """
        select s.fouls_drawn_per_36
        from main_staging.stg_player_base b
        join main_marts.mart_player_scoring s using (season, player_id)
        where b.season = ? and b.base_minutes < 100
        """,
        [SEASON],
    ).df()
    assert len(rows) > 0
    assert rows["fouls_drawn_per_36"].isna().all()


def test_fouls_drawn_start_in_2005_06_and_are_never_negative(scoring):
    first, low = scoring.execute(
        """
        select min(season), min(fouls_drawn)
        from main_staging.stg_player_base
        """
    ).fetchone()
    assert first >= "2005-06"
    assert low >= 0
    early = scoring.execute(
        """
        select count(*) from main_marts.mart_player_scoring
        where season < '2005-06' and fouls_drawn_per_36 is not null
        """
    ).fetchone()[0]
    assert early == 0


def test_the_league_draws_about_as_many_fouls_as_it_commits(scoring):
    """PFD and PF count the same fouls from either side, so a season's
    totals agree (2005-06, the first season, is within 0.3%)."""
    drawn, committed = scoring.execute(
        "select sum(fouls_drawn), sum(personal_fouls) from main_staging.stg_player_base"
        " where season = ?",
        [SEASON],
    ).fetchone()
    assert drawn == pytest.approx(committed, rel=0.003)
