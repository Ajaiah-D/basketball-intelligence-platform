"""lineup-v3: the pieces on small hand-made inputs, and the whole model on a
synthetic league, so CI covers serving without the full warehouse. The last
tests check the published backtest numbers and need every season.
"""

from datetime import date, timedelta

import duckdb
import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from ml import lineup_config as cfg
from ml import lineup_model, lineups, player_values, predict, team_ratings
from ml.lineups import BOX_STATS
from ml.train import evaluate


def _games(rows, season="2030-31") -> pd.DataFrame:
    """(game_id, date, home, away, margin or None) -> load_games' shape."""
    df = pd.DataFrame(
        rows, columns=["game_id", "game_date", "home_team_id", "away_team_id", "margin"]
    )
    df["season"] = season
    df["game_date"] = pd.to_datetime(df["game_date"])
    df["margin"] = df["margin"].astype(float)
    df["is_neutral_site"] = False
    for side in ("home", "away"):
        df[f"{side}_threes_made"], df[f"{side}_threes_tried"] = 10.0, 30.0
    return df


def _box(rows) -> pd.DataFrame:
    """(game_id, team, {player: minutes}) -> load_box's shape."""
    out = [
        {"game_id": g, "team_id": t, "player_id": p, "minutes_played": m, "plus_minus": 0}
        for g, t, players in rows
        for p, m in players.items()
    ]
    return pd.DataFrame(out).assign(**dict.fromkeys(BOX_STATS, 3))


def _table(games, box) -> pd.DataFrame:
    """The candidate table with real player ids and game ids in it."""
    table, ids = lineups.candidate_table(games, box, pd.Series(dtype="datetime64[ns]"))
    return table.assign(
        player=ids[table["player"]], game=games["game_id"].to_numpy()[table["game"]]
    )


def _roster(table, game, side=1) -> set[int]:
    rows = table[(table["game"] == game) & (table["side"] == side) & (table["on_roster"] == 1)]
    return set(rows["player"])


# -- team ratings ---------------------------------------------------------------


def test_the_second_night_of_a_scheduled_back_to_back_is_one():
    games = _games([("a", "2030-11-01", 1, 2, 5), ("b", "2030-11-04", 1, 3, None)])
    games = pd.concat([games, _games([("c", "2030-11-05", 4, 1, None)])], ignore_index=True)
    rest = team_ratings.rest_features(games)
    assert rest["home_b2b"].tolist() == [0, 0, 0]
    assert rest["away_b2b"].tolist() == [0, 0, 1]
    # A first game counts as rested; three days off does too, one does not.
    assert rest["home_rested"].tolist() == [1, 1, 1]
    assert rest["away_rested"].tolist() == [1, 1, 0]


def test_null_threes_skip_one_game_not_every_game_after_it():
    games = _games([(f"g{i}", f"2030-11-0{i + 1}", 1, 2, 5) for i in range(4)])
    games["home_threes_made"] = [12.0, np.nan, 14.0, 9.0]
    luck = team_ratings.three_point_luck(games)
    assert np.isfinite(luck).all()
    assert luck[1] == 0
    # League rate 36.7% (22 of 60) before the third game: +4 makes, same tries.
    assert luck[2] == pytest.approx(12.0)
    assert luck[3] != 0


def test_a_new_season_pulls_ratings_toward_average():
    first = _games([(f"g{i}", f"2030-11-{i + 1:02d}", 1, 2, 20) for i in range(10)])
    more = _games([("same", "2031-01-01", 1, 2, None)])
    fresh = _games([("next", "2031-10-20", 1, 2, None)], season="2031-32")
    games = pd.concat([first, more, fresh], ignore_index=True)
    out = team_ratings.filter_ratings(
        games, games["margin"].to_numpy(), np.ones(len(games)), team_ratings.TEAM_FILTER
    )
    before, after = out["home_rating"].iloc[-2], out["home_rating"].iloc[-1]
    assert before > 2
    assert after == pytest.approx(before * team_ratings.TEAM_FILTER.season_carry)


def test_a_game_without_a_result_teaches_the_ratings_nothing():
    rows = [("a", "2030-11-01", 1, 2, 20), ("c", "2030-11-05", 1, 2, 4)]
    without = _games(rows)
    with_unplayed = _games([rows[0], ("b", "2030-11-03", 1, 2, None), rows[1]])

    def last(games):
        margins = games["margin"].to_numpy()
        settings = team_ratings.TEAM_FILTER
        ratings = team_ratings.filter_ratings(games, margins, np.ones(len(games)), settings)
        return ratings.iloc[-1].to_numpy()

    np.testing.assert_allclose(last(with_unplayed), last(without))


def test_a_neutral_site_takes_the_home_edge_out_of_the_margin():
    """Four even teams whose home side wins by about 6. At a neutral site
    nobody should be favoured for being listed first, so listing the same
    two teams the other way round must give exactly the opposite margin."""
    rng = np.random.default_rng(3)
    seasons = []
    for year in range(1985, 1993):
        days = pd.date_range(f"{year}-11-01", periods=80, freq="3D")
        pairs = [rng.permutation([1, 2, 3, 4])[:2] for _ in days]
        rows = [
            (f"{year}{i:03d}", day, int(home), int(away), 6 + rng.normal(0, 4))
            for i, (day, (home, away)) in enumerate(zip(days, pairs, strict=True))
        ]
        seasons.append(_games(rows, season=f"{year}-{(year + 1) % 100:02d}"))

    def margin(home, away, neutral):
        last = _games([("next", "1993-08-01", home, away, None)], season="1992-93")
        last["is_neutral_site"] = neutral
        return team_ratings.team_margins(pd.concat([*seasons, last], ignore_index=True))[-1]

    assert margin(1, 2, False) + margin(2, 1, False) == pytest.approx(12, abs=2)
    assert margin(1, 2, True) == pytest.approx(-margin(2, 1, True), abs=1e-9)
    assert abs(margin(1, 2, True)) < 3


# -- rosters --------------------------------------------------------------------


def test_a_traded_player_changes_roster_when_he_first_appears():
    games = _games(
        [
            ("a", "2030-11-01", 1, 2, 5),
            ("b", "2030-11-03", 1, 2, 5),
            ("c", "2030-11-05", 1, 2, 5),
        ]
    )
    box = _box(
        [
            ("a", 1, {10: 30, 11: 30}),
            ("a", 2, {20: 30}),
            ("b", 1, {10: 30}),
            ("b", 2, {20: 30, 11: 30}),
            ("c", 1, {10: 30}),
            ("c", 2, {20: 30, 11: 30}),
        ]
    )
    table = _table(games, box)
    # Before his debut nothing in the box scores says he moved.
    assert _roster(table, "b", 1) == {10, 11}
    assert _roster(table, "b", -1) == {20}
    assert _roster(table, "c", 1) == {10}
    assert _roster(table, "c", -1) == {20, 11}
    # His debut is in the table for the ratings to learn from, but marked as
    # unknown beforehand.
    debut = table[(table["game"] == "b") & (table["side"] == -1) & (table["player"] == 11)]
    assert debut["on_roster"].tolist() == [0]
    assert debut["played"].tolist() == [1]


def test_a_player_who_stops_playing_leaves_the_roster():
    n = cfg.MAX_GAMES_MISSED + 3
    days = pd.date_range("2030-10-20", periods=n, freq="2D")
    games = _games([(f"g{i:02d}", d, 1, 2, 5) for i, d in enumerate(days)])
    box = _box(
        [(f"g{i:02d}", 1, {10: 30, 11: 30} if i == 0 else {10: 30}) for i in range(n)]
        + [(f"g{i:02d}", 2, {20: 30}) for i in range(n)]
    )
    table = _table(games, box)
    his = table[(table["player"] == 11) & (table["on_roster"] == 1)]
    assert his["games_missed"].max() == cfg.MAX_GAMES_MISSED
    assert _roster(table, f"g{n - 1:02d}") == {10}


def test_a_new_season_keeps_the_roster_and_restarts_its_counters():
    games = pd.concat(
        [
            _games([("a", "2031-04-01", 1, 2, 5), ("b", "2031-04-03", 1, 2, 5)]),
            _games([("c", "2031-10-20", 1, 2, None)], season="2031-32"),
        ],
        ignore_index=True,
    )
    box = _box(
        [
            ("a", 1, {10: 30, 11: 30}),
            ("a", 2, {20: 30}),
            ("b", 1, {10: 30}),
            ("b", 2, {20: 30}),
        ]
    )
    table = _table(games, box)
    opener = table[(table["game"] == "c") & (table["side"] == 1)].set_index("player")
    assert set(opener.index) == {10, 11}
    assert (opener["games_missed"] == 0).all()
    assert (opener["seen_this_season"] == 0).all()
    assert (opener["seasons_since_played"] == 1).all()


@pytest.mark.parametrize("margin", [None, 7], ids=["not played", "box score late"])
def test_a_game_without_a_box_score_marks_nobody_absent(margin):
    games = _games(
        [
            ("a", "2030-11-01", 1, 2, 5),
            ("b", "2030-11-02", 1, 2, margin),
            ("c", "2030-11-03", 1, 2, None),
        ]
    )
    table = _table(games, _box([("a", 1, {10: 30}), ("a", 2, {20: 30})]))
    last = table[table["game"] == "c"]
    assert set(last["player"]) == {10, 20}
    assert (last["games_missed"] == 0).all()
    assert (last["team_games"] == 1).all()
    # ... and the game still counts for rest.
    assert (last["back_to_back"] == 1).all()


# -- minutes --------------------------------------------------------------------


def test_minutes_add_up_to_a_full_game():
    rng = np.random.default_rng(0)
    side = np.repeat(np.arange(6), 12)
    chance, if_plays = rng.uniform(0, 1, 72), rng.uniform(2, 38, 72)
    chance[:12] = 1.0  # one side with far more minutes than there are
    minutes = lineups.share_minutes(chance, if_plays, side, 7)
    np.testing.assert_allclose(np.bincount(side, minutes), 240)
    assert (minutes >= 0).all()


def test_a_player_with_no_chance_of_playing_gets_no_minutes():
    if_plays = np.array([36.0, 34, 32, 30, 28, 24, 20, 16, 12, 8])
    side = np.zeros(10, dtype=int)
    before = lineups.share_minutes(np.ones(10), if_plays, side, 1)
    after = lineups.share_minutes(np.r_[0.0, np.ones(9)], if_plays, side, 1)
    assert after[0] == 0
    assert after.sum() == pytest.approx(240)
    assert (after[1:] > before[1:]).all()


def test_a_side_with_no_known_players_is_all_zeros():
    minutes = lineups.share_minutes(np.zeros(3), np.full(3, 20.0), np.zeros(3, dtype=int), 1)
    assert minutes.tolist() == [0, 0, 0]


# -- the whole model on a synthetic league --------------------------------------

TARGET = "2005-06"
TEAMS = range(1, 7)
STANDARD_BOX = ", ".join(f"{s} integer" for s in BOX_STATS)


def _label(year: int) -> str:
    return f"{year}-{(year + 1) % 100:02d}"


def _league():
    """Six teams of nine from 1985-86 to 2005-06, better players on lower
    team ids. Returns (games, player box) as rows for the warehouse."""
    rng = np.random.default_rng(1)
    games, box = [], []
    for year in range(1985, 2006):
        season, day = _label(year), date(year, 11, 1)
        for round_ in range(20 if year < 1996 else 45):
            order = rng.permutation(list(TEAMS))
            for k in range(3):
                home, away = int(order[2 * k]), int(order[2 * k + 1])
                game_id = f"002{year % 100:02d}{round_ * 3 + k:05d}"
                margin = int(np.rint(2 * (away - home) + 3 + rng.normal(0, 11))) or 1
                points = 100 + max(margin, 0), 100 + max(-margin, 0)
                games.append((season, game_id, day, False, home, away, *points, margin, margin > 0))
                if year < 1996:
                    continue
                for team, sign in ((home, 1), (away, -1)):
                    for n in range(9):
                        if rng.random() < 0.12:
                            continue
                        minutes = int(np.clip(36 - 3 * n + rng.integers(-3, 4), 1, 44))
                        stats = rng.poisson(minutes / 48 * np.linspace(20, 2, len(BOX_STATS)))
                        plus = int(sign * margin * minutes / 48)
                        player = team * 100 + n
                        box.append((season, player, team, game_id, minutes, plus, *stats.tolist()))
            day += timedelta(days=1 if round_ % 4 == 0 else 2)
    return games, box


@pytest.fixture(scope="module")
def league():
    return _league()


def _warehouse(league, before: date | None = None, days: int = 7):
    """The league in an in-memory warehouse. With `before`, as it stood on
    that morning: that date's games and later ones are only scheduled."""
    games, box = league
    con = duckdb.connect(":memory:")
    con.execute("create schema main_marts")
    con.execute("create schema main_staging")
    con.execute(
        "create table main_marts.fct_team_game (season varchar, game_id varchar, game_date date, "
        "is_neutral_site boolean, home_team_id bigint, away_team_id bigint, home_points integer, "
        "away_points integer, margin integer, home_won boolean)"
    )
    con.execute(
        "create table main_staging.stg_player_game_logs (season varchar, player_id bigint, "
        f"team_id bigint, game_id varchar, minutes_played integer, plus_minus integer, {STANDARD_BOX})"
    )
    con.execute(
        "create table main_staging.stg_schedule (season varchar, game_id varchar, game_date date, "
        "home_team_id bigint, away_team_id bigint, is_neutral_site boolean, game_status integer, "
        "is_regular_season boolean)"
    )
    played = pd.DataFrame(games, columns=_columns(con, "main_marts.fct_team_game"))
    logs = pd.DataFrame(box, columns=_columns(con, "main_staging.stg_player_game_logs"))
    if before is not None:
        later = played[(played["game_date"] >= before) & (played["season"] == TARGET)]
        later = later[later["game_date"] < before + timedelta(days=days)]
        slate = later[_columns(con, "main_staging.stg_schedule")[:6]].assign(status=1, regular=True)
        con.register("slate", slate)
        con.execute("insert into main_staging.stg_schedule select * from slate")
        played = played[played["game_date"] < before]
        logs = logs[logs["game_id"].isin(played["game_id"])]
    con.execute("insert into main_marts.fct_team_game select * from played")
    con.execute("insert into main_staging.stg_player_game_logs select * from logs")
    con.execute(
        "create table main_staging.stg_team_game_logs as "
        "select game_id, unnest([home_team_id, away_team_id]) as team_id, "
        "9 + home_points % 5 as three_pointers_made, 30 as three_pointers_attempted "
        "from main_marts.fct_team_game"
    )
    con.execute(
        "create table main_marts.mart_player_bio as select distinct player_id, "
        "date '1975-01-01' as birthdate from main_staging.stg_player_game_logs"
    )
    return con


def _columns(con, table: str) -> list[str]:
    return [r[0] for r in con.execute(f"describe {table}").fetchall()]


def _target_days(league) -> list[date]:
    return sorted({g[2] for g in league[0] if g[0] == TARGET})


@pytest.fixture(scope="module")
def full_backtest(league):
    return lineup_model.backtest(_warehouse(league), TARGET).set_index("game_id")


@pytest.fixture(scope="module")
def morning(league):
    """A mid-season date, and what is served that morning."""
    day = _target_days(league)[20]
    out = predict.fit_and_predict(_warehouse(league, day), as_of=day)
    return day, out.set_index("game_id")


def _assert_same(a: pd.DataFrame, b: pd.DataFrame, ids=None) -> None:
    ids = a.index if ids is None else ids
    assert len(ids) > 0
    for column in ("predicted_margin", "win_probability"):
        np.testing.assert_allclose(a.loc[ids, column], b.loc[ids, column], atol=1e-9)


def test_the_backtest_finds_the_better_teams(full_backtest):
    scores = evaluate(full_backtest)
    assert scores["n"] == 45 * 3
    assert scores["log_loss"] < 0.67


def test_a_served_prediction_is_the_backtest_s(full_backtest, morning):
    """Same games, once with the season finished and once with nothing from
    that morning on: if a later result leaked in, they would differ."""
    day, served = morning
    today = served.index[pd.to_datetime(served["game_date"]).dt.date == day]
    assert len(today) == 3
    _assert_same(served, full_backtest, today)
    assert len(served) > 3  # the days after it are served too


def test_later_results_change_nothing_before_them(league, full_backtest):
    day = _target_days(league)[20]
    games, box = league
    flipped = [
        (*g[:6], g[7], g[6], -g[8], not g[9]) if g[0] == TARGET and g[2] >= day else g
        for g in games
    ]
    after = {g[1] for g in games if g[0] == TARGET and g[2] >= day}
    other_box = [(*b[:4], 48 - b[4], -b[5], *b[6:]) if b[3] in after else b for b in box]
    changed = lineup_model.backtest(_warehouse((flipped, other_box)), TARGET).set_index("game_id")
    earlier = [g[1] for g in games if g[0] == TARGET and g[2] <= day]
    _assert_same(changed, full_backtest, earlier)
    # The check can fail: the games after it did move.
    later = [g[1] for g in games if g[0] == TARGET and g[2] > day]
    moved = changed.loc[later, "predicted_margin"] - full_backtest.loc[later, "predicted_margin"]
    assert moved.abs().max() > 0.1


def test_a_debut_does_not_give_itself_away(league, full_backtest):
    """A star nobody has seen turns up for the home team. His box score is in
    the data, so the backtest could count him in the game he debuts in, and
    no pick made before tip-off could. Only the games after it may move."""
    games, box = league
    day = _target_days(league)[20]
    debut = next(g for g in games if g[2] == day)
    star = (TARGET, 9999, debut[4], debut[1], 40, 25, *[30] * len(BOX_STATS))
    out = lineup_model.backtest(_warehouse((games, [*box, star])), TARGET).set_index("game_id")
    _assert_same(out, full_backtest, [debut[1]])
    after = next(g for g in games if g[0] == TARGET and g[2] > day and debut[4] in (g[4], g[5]))
    moved = out.loc[after[1], "predicted_margin"] - full_backtest.loc[after[1], "predicted_margin"]
    assert abs(moved) > 0.1


def test_a_day_with_some_games_played_serves_the_rest(league, morning):
    day, served = morning
    con = _warehouse(league, day)
    done = next(g for g in league[0] if g[2] == day)
    con.execute("insert into main_marts.fct_team_game values (?,?,?,?,?,?,?,?,?,?)", list(done))
    logs = [b for b in league[1] if b[3] == done[1]]
    con.executemany(
        f"insert into main_staging.stg_player_game_logs values ({','.join('?' * len(logs[0]))})",
        logs,
    )
    # The schedule still says "not started": the result wins.
    out = predict.fit_and_predict(con, day, day).set_index("game_id")
    assert done[1] not in out.index
    assert len(out) == 2
    _assert_same(out, served)


def test_opening_night_and_a_team_without_any_history(league):
    day = _target_days(league)[0]
    con = _warehouse(league, day, days=1)
    con.execute(
        "insert into main_staging.stg_schedule values (?, 'new', ?, 99, 98, false, 1, true)",
        [TARGET, day],
    )
    out = predict.fit_and_predict(con, day, day).set_index("game_id")
    assert len(out) == 4
    # Two unknown teams are two average ones: only the home edge is left.
    assert 0 < out.loc["new", "predicted_margin"] < 6
    assert out["win_probability"].between(0.01, 0.99).all()


def test_a_missing_box_score_is_survivable(league, morning):
    day, served = morning
    con = _warehouse(league, day)
    last = con.execute("select max(game_id) from main_marts.fct_team_game").fetchone()[0]
    for table in ("stg_player_game_logs", "stg_team_game_logs"):
        con.execute(f"delete from main_staging.{table} where game_id = ?", [last])
    out = predict.fit_and_predict(con, as_of=day).set_index("game_id")
    moved = (out["win_probability"] - served["win_probability"]).abs()
    assert moved.notna().all()
    assert moved.max() < 0.05


# -- what is on the slate, and what stops a run ---------------------------------


@pytest.fixture
def small(league):
    day = _target_days(league)[20]
    return day, _warehouse(league, day)


def test_a_past_game_without_a_result_is_not_predicted(small):
    day, con = small
    add = "insert into main_staging.stg_schedule values (?, ?, ?, 1, 2, false, ?, true)"
    con.execute(add, [TARGET, "postponed", day - timedelta(days=1), 1])
    con.execute(add, [TARGET, "late", day - timedelta(days=1), 3])
    slate = predict.upcoming_slate(con, day + timedelta(days=7), day)
    assert not {"postponed", "late"} & set(slate["game_id"])
    # The late one was played, so it counts for rest; the postponed one wasn't.
    games = lineup_model.load_games(con, slate, day).set_index("game_id")
    assert "postponed" not in games.index
    assert pd.isna(games.loc["late", "margin"])


def test_a_game_listed_twice_is_predicted_once_on_its_new_date(small):
    day, con = small
    add = "insert into main_staging.stg_schedule values (?, 'moved', ?, 1, 2, false, 1, true)"
    con.execute(add, [TARGET, day + timedelta(days=1)])
    con.execute(add, [TARGET, day + timedelta(days=3)])
    slate = predict.upcoming_slate(con, day + timedelta(days=7), day).set_index("game_id")
    assert pd.Timestamp(slate.loc["moved", "game_date"]).date() == day + timedelta(days=3)


def test_duplicate_results_stop_the_run(small):
    day, con = small
    con.execute(
        "insert into main_marts.fct_team_game "
        "select * from main_marts.fct_team_game order by game_id desc limit 1"
    )
    with pytest.raises(ValueError, match="duplicate results"):
        predict.fit_and_predict(con, as_of=day)


def test_a_missing_season_stops_the_run(small):
    day, con = small
    con.execute("delete from main_marts.fct_team_game where season in ('1991-92', '2001-02')")
    with pytest.raises(ValueError, match="1991-92, 2001-02"):
        predict.fit_and_predict(con, as_of=day)


def test_a_season_without_player_box_scores_stops_the_run(small):
    day, con = small
    con.execute("delete from main_staging.stg_player_game_logs where season = '2001-02'")
    with pytest.raises(ValueError, match=r"player box scores.*2001-02"):
        predict.fit_and_predict(con, as_of=day)


def test_results_from_the_future_stop_the_run(small):
    day, con = small
    slate = predict.upcoming_slate(con, day + timedelta(days=7), day)
    with pytest.raises(ValueError, match="after"):
        lineup_model.predict_slate(con, slate, day - timedelta(days=30))


def test_a_repeated_row_for_a_late_result_is_harmless(small):
    day, con = small
    add = "insert into main_staging.stg_schedule values (?, 'late', ?, ?, 2, false, 3, true)"
    for _ in range(2):
        con.execute(add, [TARGET, day - timedelta(days=1), 1])
    slate = predict.upcoming_slate(con, day + timedelta(days=7), day)
    games = lineup_model.load_games(con, slate, day)
    assert (games["game_id"] == "late").sum() == 1
    # Two rows that disagree about the teams are another matter.
    con.execute(add, [TARGET, day - timedelta(days=1), 3])
    with pytest.raises(ValueError, match="duplicate games in the schedule"):
        lineup_model.load_games(con, slate, day)


def test_no_birthdates_at_all_stops_the_run(small):
    day, con = small
    con.execute("update main_marts.mart_player_bio set birthdate = null")
    with pytest.raises(ValueError, match="needs birthdates"):
        predict.fit_and_predict(con, as_of=day)


def test_null_minutes_are_logged(small, caplog):
    _, con = small
    games = lineup_model.load_games(con)
    lineup_model.load_box(con, games)
    assert "no minutes" not in caplog.text
    con.execute(
        "update main_staging.stg_player_game_logs set minutes_played = null "
        "where game_id = (select max(game_id) from main_staging.stg_player_game_logs) "
        "and player_id % 100 = 0"
    )
    lineup_model.load_box(con, games)
    assert "player box scores have no minutes" in caplog.text


def test_the_spread_is_the_size_of_the_model_s_own_errors():
    """Margins with a known noise of 12 points: the probabilities must use
    that spread. 10% wider would be 13.2."""
    rng = np.random.default_rng(5)
    n = 8000
    x = rng.normal(0, 6, n)
    features = pd.DataFrame(
        {
            "game_id": [str(i) for i in range(n)],
            "season": np.where(np.arange(n) < n - 100, "2004-05", TARGET),
            "margin": x + rng.normal(0, 12, n),
            **{c: rng.normal(0, 1, n) for c in lineup_model.STACK_COLUMNS},
            "team_margin": x,
        }
    )
    out = lineup_model.predict_season(features, TARGET)
    spread = out["predicted_margin"] / norm.ppf(out["win_probability"])
    assert spread.to_numpy() == pytest.approx(12, rel=0.03)


def test_a_hole_in_the_features_stops_the_run():
    features = pd.DataFrame(
        {
            "game_id": ["a", "b", "c"],
            "season": ["2003-04", "2004-05", "2005-06"],
            "margin": [3.0, -2.0, np.nan],
            **{c: [1.0, 2.0, 3.0] for c in lineup_model.STACK_COLUMNS},
        }
    )
    assert lineup_model.predict_season(features, TARGET)["predicted_margin"].notna().all()
    features.loc[2, "team_margin"] = np.nan
    with pytest.raises(ValueError, match="team_margin"):
        lineup_model.predict_season(features, TARGET)


# -- on the full warehouse ------------------------------------------------------


@pytest.fixture(scope="module")
def real_backtest(con):
    return lineup_model.backtest(con)


@pytest.mark.full_warehouse
def test_the_backtest_reproduces_the_exam(con, real_backtest):
    """The scores the model was accepted on: 2023-24 to 2026-12-28, 4,171
    games. The tolerance is for corrections the source makes to old games."""
    days = con.execute("select game_id, game_date from main_marts.fct_team_game").df()
    exam = real_backtest.merge(days, on="game_id")
    exam = exam[(exam["season"] >= "2023-24") & (exam["game_date"] <= "2026-12-28")]
    scores = evaluate(exam)
    assert scores["n"] == 4171
    assert scores["accuracy"] == pytest.approx(0.6761, abs=0.002)
    assert scores["log_loss"] == pytest.approx(0.5983, abs=0.001)
    assert scores["brier"] == pytest.approx(0.2062, abs=0.0005)
    assert scores["margin_mae"] == pytest.approx(10.98, abs=0.02)


@pytest.mark.full_warehouse
@pytest.mark.parametrize("day", [date(2025, 10, 21), date(2026, 12, 4)])
def test_serving_reproduces_the_backtest(con, real_backtest, day):
    """The warehouse as it was that morning gives the backtest's numbers."""
    past = duckdb.connect(":memory:")
    for table, rule in {
        "main_marts.fct_team_game": "select * from {} where game_date < ?",
        "main_staging.stg_team_game_logs": "select * from {} where game_date < ?",
        "main_staging.stg_player_game_logs": "select * from {} where game_date < ?",
        "main_staging.stg_schedule": "select * replace (1 as game_status) from {} where game_date >= ?",
        "main_marts.mart_player_bio": "select * from {} where ?::date is not null",
    }.items():
        frame = con.execute(rule.format(table), [day]).df()
        past.register("frame", frame)
        past.execute(f"create schema if not exists {table.split('.')[0]}")
        past.execute(f"create table {table} as select * from frame")
    served = predict.fit_and_predict(past, day, day).set_index("game_id")
    _assert_same(served, real_backtest.set_index("game_id"))


def test_player_filter_has_room_for_every_player():
    table = pd.DataFrame({"season": [0, 1, 2, 3, 3], "player": [1, 2, 3, 4, 5]})
    assert player_values._slots_needed(table) == 4
