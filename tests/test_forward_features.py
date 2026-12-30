"""ml.features.forward_features: rest and form for games not played yet.

ridge-v2, the benchmark model, is fit on mart_game_features and served with
these, so they must mean exactly what the mart means. The parity tests below are
the main check: take games that have been played, work their features out
forward as if they were still scheduled (from the games before them only),
and compare with the mart's values for them. Synthetic tests pin the cases
the parity tests can't show: a back-to-back whose first night is itself
still only scheduled, and a played game that sorts after the slate.
"""

from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from ml import ridge_v2
from ml.features import (
    FEATURE_COLUMNS,
    FORM_COLUMNS,
    REST_COLUMNS,
    forward_features,
    load_played_results,
)

SEASON = "2030-31"


def _played(rows) -> pd.DataFrame:
    """(game_id, date, home, away, margin) -> load_played_results' shape."""
    df = pd.DataFrame(
        rows, columns=["game_id", "game_date", "home_team_id", "away_team_id", "margin"]
    )
    df["season"] = df.get("season", SEASON)
    df["game_date"] = pd.to_datetime(df["game_date"])
    df["home_won"] = df["margin"] > 0
    return df


def _slate(rows, season: str = SEASON) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["game_id", "game_date", "home_team_id", "away_team_id"])
    df["season"] = season
    df["game_date"] = pd.to_datetime(df["game_date"])
    return df


def _by_game(features: pd.DataFrame) -> pd.DataFrame:
    return features.set_index("game_id")


# -- synthetic ------------------------------------------------------------------


def test_the_second_night_of_a_scheduled_back_to_back_is_one():
    """Team 1 plays tomorrow and the day after. Neither is played yet, and
    the second is still a back-to-back."""
    played = _played([("p1", "2030-11-01", 1, 2, 5)])
    slate = _slate([("s1", "2030-11-04", 1, 3), ("s2", "2030-11-05", 4, 1)])
    out = _by_game(forward_features(played, slate))
    assert out.loc["s1", "home_days_rest"] == 3
    assert not out.loc["s1", "home_back_to_back"]
    assert out.loc["s2", "away_days_rest"] == 1
    assert out.loc["s2", "away_back_to_back"]


def test_a_team_s_first_game_has_no_rest_and_no_form():
    """As in the mart: null days_rest, back_to_back false, 0 games played
    and null averages."""
    played = _played([("p1", "2030-11-01", 1, 2, 5)])
    out = _by_game(forward_features(played, _slate([("s1", "2030-11-02", 3, 1)])))
    row = out.loc["s1"]
    assert pd.isna(row["home_days_rest"]) and not row["home_back_to_back"]
    assert row["home_games_played"] == 0
    for col in ("home_season_margin", "home_season_win_pct", "home_last5_margin"):
        assert pd.isna(row[col])
    assert row["away_days_rest"] == 1 and row["away_back_to_back"]
    assert row["away_games_played"] == 1


def test_last_season_does_not_count():
    played = _played([("p1", "2030-04-10", 1, 2, 5)])
    played["season"] = "2029-30"
    out = _by_game(forward_features(played, _slate([("s1", "2030-10-25", 1, 2)])))
    assert pd.isna(out.loc["s1", "home_days_rest"])
    assert out.loc["s1", "home_games_played"] == 0


def test_form_is_the_played_games_and_the_windows_are_five_and_ten():
    # Team 1 at home in 12 games with margins 1..12 (all wins).
    days = pd.date_range("2030-11-01", periods=12, freq="2D")
    played = _played([(f"p{i}", d, 1, 2, i + 1) for i, d in enumerate(days)])
    later = (days[-1] + timedelta(days=3)).strftime("%Y-%m-%d")
    out = _by_game(forward_features(played, _slate([("s1", later, 2, 1)])))
    row = out.loc["s1"]
    margins = np.arange(1, 13, dtype=float)
    assert row["away_games_played"] == 12
    assert row["away_season_margin"] == pytest.approx(margins.mean())
    assert row["away_season_win_pct"] == pytest.approx(1.0)
    assert row["away_last5_margin"] == pytest.approx(margins[-5:].mean())
    assert row["away_last10_margin"] == pytest.approx(margins[-10:].mean())
    # Team 2 lost all twelve.
    assert row["home_season_margin"] == pytest.approx(-margins.mean())
    assert row["home_season_win_pct"] == pytest.approx(0.0)
    assert row["away_days_rest"] == 3


def test_form_does_not_count_the_slate_s_earlier_games():
    """A scheduled game has no result: the second slate game sees the same
    form as the first."""
    played = _played([("p1", "2030-11-01", 1, 2, 5)])
    slate = _slate([("s1", "2030-11-03", 1, 3), ("s2", "2030-11-06", 1, 4)])
    out = _by_game(forward_features(played, slate))
    assert out.loc["s2", "home_games_played"] == 1
    assert out.loc["s2", "home_season_margin"] == out.loc["s1", "home_season_margin"] == 5.0
    assert out.loc["s2", "home_days_rest"] == 3


def test_a_played_game_after_the_slate_game_is_ignored():
    played = _played([("p1", "2030-11-01", 1, 2, 5), ("p2", "2030-11-09", 1, 2, 7)])
    out = _by_game(forward_features(played, _slate([("s1", "2030-11-05", 1, 3)])))
    assert out.loc["s1", "home_games_played"] == 1
    assert out.loc["s1", "home_days_rest"] == 4


def test_an_empty_slate_gives_the_columns_and_no_rows():
    out = forward_features(_played([("p1", "2030-11-01", 1, 2, 5)]), _slate([]))
    assert out.empty
    assert list(out.columns) == ["game_id", *REST_COLUMNS, *FORM_COLUMNS]


def test_the_forward_columns_are_the_mart_s_and_cover_what_is_served():
    assert set(REST_COLUMNS) | set(FORM_COLUMNS) <= set(FEATURE_COLUMNS)
    elo = {"home_elo_pre", "away_elo_pre", "elo_diff"}
    assert set(ridge_v2.SERVED_COLUMNS) <= elo | set(REST_COLUMNS) | set(FORM_COLUMNS)
    assert "is_neutral_site" not in ridge_v2.SERVED_COLUMNS


# -- parity with mart_game_features ---------------------------------------------

COLUMNS = [*REST_COLUMNS, *FORM_COLUMNS]


def _numeric(series: pd.Series) -> np.ndarray:
    return pd.to_numeric(series.astype("Float64"), errors="coerce").astype(float).to_numpy()


def _mismatches(forward: pd.DataFrame, mart: pd.DataFrame, columns) -> list[str]:
    mart = mart.loc[forward.index]
    out = []
    for col in columns:
        a, b = _numeric(forward[col]), _numeric(mart[col])
        same = np.isclose(a, b, rtol=0, atol=1e-9) | (np.isnan(a) & np.isnan(b))
        out += [
            f"{gid} {col}: forward {x} mart {y}"
            for gid, x, y in zip(forward.index[~same], a[~same], b[~same], strict=True)
        ]
    return out


@pytest.fixture(scope="module")
def played(con):
    return load_played_results(con)


@pytest.fixture(scope="module")
def mart(con):
    return con.execute("select * from main_marts.mart_game_features").df().set_index("game_id")


def _day_by_day(played: pd.DataFrame, mart: pd.DataFrame, season: str) -> list[str]:
    """Each day of `season` as a slate, from every game before that day
    (the previous season's included, which must not count)."""
    games = played[played["season"] == season]
    if games.empty:
        pytest.skip(f"no {season} games in this warehouse")
    start = games["game_date"].min() - timedelta(days=400)
    bad: list[str] = []
    for day, slate in games.groupby("game_date"):
        before = played[(played["game_date"] < day) & (played["game_date"] >= start)]
        bad += _mismatches(_by_game(forward_features(before, slate)), mart, COLUMNS)
    return bad


def test_parity_with_the_mart_day_by_day_2024_25(played, mart):
    """The CI fixtures hold 2024-25 whole: every game's forward features,
    from the games before its day, equal the mart's."""
    assert _day_by_day(played, mart, "2024-25") == []


@pytest.mark.full_warehouse
@pytest.mark.parametrize(
    "season",
    # A normal season, both lockout seasons, the bubble restart, the
    # first season of the window and the season in progress.
    ["1998-99", "2005-06", "2011-12", "2019-20", "2025-26", "2026-27"],
)
def test_parity_with_the_mart_day_by_day(played, mart, season):
    assert _day_by_day(played, mart, season) == []


def test_week_long_slates_get_the_mart_s_rest(played, mart):
    """Seven days at once, from the games before the first: rest counts the
    slate's own earlier games, so it still equals the mart's for every game.
    Form is the latest known, so it equals the mart's on the first day."""
    games = played[played["season"] == "2024-25"].copy()
    first = games["game_date"].min()
    games["week"] = (games["game_date"] - first).dt.days // 7
    rest_bad: list[str] = []
    form_bad: list[str] = []
    for _, slate in games.groupby("week"):
        start = slate["game_date"].min()
        before = played[(played["game_date"] < start) & (played["season"] == "2024-25")]
        forward = _by_game(forward_features(before, slate))
        rest_bad += _mismatches(forward, mart, REST_COLUMNS)
        day_one = slate.loc[slate["game_date"] == start, "game_id"].astype(str)
        form_bad += _mismatches(forward.loc[day_one], mart, FORM_COLUMNS)
    assert rest_bad == []
    assert form_bad == []
