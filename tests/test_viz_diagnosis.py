"""The diagnosis charts (dashboard/lib/viz_diagnosis.py): the league-ranks
profile and the player breakdown.

Pure: hand-built mart_team_profile rows and rotations, no warehouse or
Streamlit.
"""

import math

import pandas as pd

from dashboard.lib import diagnosis, viz, viz_diagnosis
from dashboard.lib import theme as T


def _row(pctile: float = 50.0, rank: int = 15) -> dict:
    """A profile row with every stat at the same value, rank and percentile."""
    row: dict = {}
    for stat in diagnosis.PROFILE_STATS:
        row[stat.key] = 50.0
        row[f"{stat.key}_rank"] = rank
        row[f"{stat.key}_pctile"] = pctile
    return row


def _bars(fig):
    """(category, x, colour, text) for each row that has a bar."""
    trace = fig.data[0]
    return [
        (y, x, c, t)
        for y, x, c, t in zip(trace.y, trace.x, trace.marker.color, trace.text, strict=True)
        if x is not None
    ]


def test_one_bar_per_profile_stat_and_one_label_per_group():
    fig = viz_diagnosis.profile_chart(_row())
    bars = _bars(fig)
    assert [b[0] for b in bars] == [s.key for s in diagnosis.PROFILE_STATS]
    ticks = list(fig.layout.yaxis.ticktext)
    for group in ("OFFENSE", "DEFENSE", "STYLE"):
        assert sum(group in t for t in ticks) == 1
    assert fig.layout.showlegend is False


def test_height_grows_with_the_rows():
    full = viz_diagnosis.profile_chart(_row())
    fewer = _row()
    for stat in diagnosis.PROFILE_STATS[:5]:
        fewer[f"{stat.key}_pctile"] = math.nan
    short = viz_diagnosis.profile_chart(fewer)
    assert len(_bars(short)) == len(diagnosis.PROFILE_STATS) - 5
    assert short.layout.height < full.layout.height


def test_colours_follow_the_percentile_and_style_rows_are_muted():
    judged = [s.key for s in diagnosis.PROFILE_STATS if s.judged]
    unjudged = [s.key for s in diagnosis.PROFILE_STATS if not s.judged]
    for pctile, expected in ((100.0, T.GOOD), (0.0, T.CRITICAL)):
        bars = {b[0]: b[2] for b in _bars(viz_diagnosis.profile_chart(_row(pctile)))}
        assert all(bars[k].lower() == expected.lower() for k in judged)
        assert all(bars[k] == T.CHART.MUTED for k in unjudged)

    mid = {b[0]: b[2] for b in _bars(viz_diagnosis.profile_chart(_row(50.0)))}
    assert mid["offensive_rating"] == viz_diagnosis.PROFILE_NEUTRAL
    assert viz_diagnosis.PROFILE_NEUTRAL != T.CHART.MUTED


def test_the_scale_runs_red_to_green():
    reds = [viz_diagnosis._hex_rgb(viz_diagnosis.percentile_color(p))[0] for p in (0, 25, 50)]
    greens = [viz_diagnosis._hex_rgb(viz_diagnosis.percentile_color(p))[1] for p in (50, 75, 100)]
    assert reds == sorted(reds, reverse=True)
    assert greens == sorted(greens)


def test_labels_carry_value_and_rank():
    row = _row(pctile=93.1, rank=3)
    row["effective_fg_pct"] = 56.14
    row["offensive_rating"] = 117.6
    row["pace"] = 104.22
    row["pace_rank"] = 1
    row["three_pt_rate"] = 40.3
    row["three_pt_rate_rank"] = 29
    texts = {b[0]: b[3] for b in _bars(viz_diagnosis.profile_chart(row))}
    assert texts["effective_fg_pct"] == "56.1% · #3"
    assert texts["offensive_rating"] == "117.6 · #3"
    # Style ranks say what they count, as a plain rank from the top.
    assert texts["pace"] == "104.2 · #1 fastest"
    assert texts["three_pt_rate"] == "40.3% · #29 in threes"


def test_style_hover_counts_the_league():
    row = _row()
    row["pace_rank"] = 22
    hovers = viz_diagnosis.profile_chart(row, league_size=23).data[0].hovertext
    assert any("#22 of 23 fastest" in h for h in hovers)
    assert any("in threes taken" in h for h in hovers)


def test_short_bars_label_outside_on_a_background():
    fig = viz_diagnosis.profile_chart(_row(pctile=10.0))
    trace = fig.data[0]
    bars = [i for i, x in enumerate(trace.x) if x is not None]
    assert all(trace.textposition[i] == "none" for i in bars)
    labels = [a for a in fig.layout.annotations if a.text != "league median"]
    assert len(labels) == len(bars)
    assert all(a.bgcolor and a.xanchor == "left" for a in labels)

    long = viz_diagnosis.profile_chart(_row(pctile=100.0))
    assert all(p == "inside" for p in long.data[0].textposition if p != "none")
    assert [a.text for a in long.layout.annotations] == ["league median"]


def test_hover_explains_each_stat():
    hovers = viz_diagnosis.profile_chart(_row()).data[0].hovertext
    assert any("Possessions per 48 minutes" in h for h in hovers)


def test_a_dashed_median_line():
    fig = viz_diagnosis.profile_chart(_row())
    lines = [s for s in fig.layout.shapes if s.x0 == 50 and s.x1 == 50]
    assert len(lines) == 1 and lines[0].line.dash == "dash"


def test_no_ranks_draws_a_sentence_not_an_empty_axis():
    empty = dict.fromkeys(_row(), math.nan)
    fig = viz_diagnosis.profile_chart(empty)
    assert len(fig.data) == 0
    assert len(fig.layout.annotations) == 1


# --- The player breakdown chart ----------------------------------------------------

AREAS = {a.key: a for a in diagnosis.AREAS}


def _rotation(**overrides) -> pd.DataFrame:
    """Three players, most minutes first, with every area measure and its
    league median."""
    rows = pd.DataFrame(
        {
            "player_id": [1, 2, 3],
            "player": ["Ann Able", "Ben Best", "Cy Cole"],
            "games_played": [70, 60, 12],
            "minutes": [2400.0, 1500.0, 150.0],
        }
    )
    for col in diagnosis.driver_measures():
        rows[col] = [10.0, 20.0, 30.0]
        rows[f"{col}_league_median"] = 18.0
    for col, values in overrides.items():
        rows[col] = values
    return rows


def test_one_dot_per_player_in_minutes_order_in_the_team_colour():
    fig = viz_diagnosis.drivers_chart(_rotation(), AREAS["playmaking"], "OKC")
    assert len(fig.data) == 1
    trace = fig.data[0]
    assert list(trace.y) == ["p1", "p2", "p3"]
    assert list(trace.x) == [10.0, 20.0, 30.0]
    assert trace.marker.color == T.team_color("OKC")
    assert list(fig.layout.yaxis.ticktext) == ["Ann Able", "Ben Best", "Cy Cole"]
    assert fig.layout.yaxis.autorange == "reversed"
    assert fig.layout.yaxis.type == "category"
    assert fig.layout.showlegend is False


def test_dot_size_follows_minutes():
    sizes = list(
        viz_diagnosis.drivers_chart(_rotation(), AREAS["playmaking"], "OKC").data[0].marker.size
    )
    assert sizes == sorted(sizes, reverse=True)
    assert sizes[0] == viz_diagnosis._DOT_MAX_PX
    assert sizes[-1] >= viz_diagnosis._DOT_MIN_PX


def test_a_dashed_median_line_and_label_per_measure():
    fig = viz_diagnosis.drivers_chart(_rotation(), AREAS["scoring"], "BOS")
    # Two measures: two panels on their own x axes, sharing the rows.
    assert [t.xaxis for t in fig.data] == ["x", "x2"]
    assert all(t.yaxis == "y" for t in fig.data)
    lines = [s for s in fig.layout.shapes if s.line.dash == "dash"]
    assert [(s.xref, s.x0) for s in lines] == [("x", 18.0), ("x2", 18.0)]
    labels = [a.text for a in fig.layout.annotations if a.text.startswith("median")]
    assert labels == ["median 18.0%", "median 18.0%"]
    assert fig.layout.xaxis.title.text == "TS%"
    assert fig.layout.xaxis2.title.text == "USG%"
    left, right = fig.layout.xaxis.domain, fig.layout.xaxis2.domain
    assert left[1] < right[0]


def test_the_range_holds_every_value_and_the_median():
    rows = _rotation(assist_pct=[5.0, 6.0, 7.0], assist_pct_league_median=40.0)
    lo, hi = viz_diagnosis.drivers_chart(rows, AREAS["playmaking"], "OKC").layout.xaxis.range
    assert lo < 5.0 and hi > 40.0


def test_a_missing_value_reads_not_available():
    rows = _rotation(def_on_minus_off=[-3.0, None, None])
    fig = viz_diagnosis.drivers_chart(rows, AREAS["on_off"], "OKC")
    notes = [a for a in fig.layout.annotations if a.text == "not available"]
    assert [a.y for a in notes] == ["p2", "p3"]
    assert fig.layout.xaxis.zeroline is True  # on/off is a difference


def test_the_hover_names_the_value_the_median_and_the_glossary():
    fig = viz_diagnosis.drivers_chart(_rotation(), AREAS["fouling"], "OKC")
    hover = fig.data[0].hovertext[0]
    assert "Ann Able" in hover and "Fouls per 36 10.0" in hover
    assert "league median 18.0" in hover
    assert "2,400 min · 70 games for this team" in hover
    assert "Personal fouls per 36" in hover


def test_no_rotation_gives_the_placeholder():
    fig = viz_diagnosis.drivers_chart(_rotation().iloc[0:0], AREAS["fouling"], "OKC")
    assert not fig.data


# --- The any-two-stats scatter -------------------------------------------------------


def _league(n: int = 30) -> pd.DataFrame:
    """n teams with an "off" stat (higher is better) and a "dfn" stat (lower
    is better), each with the 1-n rank the mart would give it."""
    off = [100.0 + i for i in range(n)]
    dfn = [120.0 - 0.5 * i + (i % 3) for i in range(n)]
    df = pd.DataFrame(
        {
            "team_abbreviation": [f"T{i:02d}" for i in range(n)],
            "team_name": [f"Team {i}" for i in range(n)],
            "off": off,
            "dfn": dfn,
        }
    )
    df["off_rank"] = df["off"].rank(ascending=False, method="min").astype(int)
    df["dfn_rank"] = df["dfn"].rank(ascending=True, method="min").astype(int)
    return df


def _scatter(df=None, **kwargs):
    kwargs.setdefault("label_top", 30)
    return viz_diagnosis.stat_scatter(
        _league() if df is None else df,
        "off",
        "dfn",
        "team_abbreviation",
        "team_abbreviation",
        **kwargs,
    )


def test_scatter_draws_one_dot_per_team_and_the_pick_as_its_own_trace():
    fig = _scatter(highlight="T07")
    assert sum(len(t.x) for t in fig.data) == 30
    pick = [t for t in fig.data if list(t.text) == ["T07"] and len(t.x) == 1]
    assert len(pick) == 1
    others = next(t for t in fig.data if t is not pick[0])
    assert len(others.x) == 29
    # Bigger and outlined against the rest, and still in the team's colour.
    assert pick[0].marker.size > others.marker.size
    assert pick[0].marker.line.width > others.marker.line.width
    assert list(pick[0].marker.color) == [T.team_color("T07")]


def test_scatter_dots_take_the_team_colours():
    fig = _scatter(highlight="T07", label_top=40)
    others = fig.data[0]
    codes = [a for a in _league()["team_abbreviation"] if a != "T07"]
    assert list(others.text) == codes
    assert list(others.marker.color) == [T.team_color(a) for a in codes]


def test_scatter_without_a_highlight_has_one_trace():
    fig = _scatter()
    assert len(fig.data) == 1 and len(fig.data[0].x) == 30


def test_scatter_dashed_league_average_lines_at_the_means():
    df = _league()
    fig = _scatter(df)
    dashed = [s for s in fig.layout.shapes if s.line.dash == "dash"]
    xs = [s.x0 for s in dashed if s.x0 == s.x1]
    ys = [s.y0 for s in dashed if s.y0 == s.y1]
    assert xs == [df["off"].mean()] and ys == [df["dfn"].mean()]
    # Only the average is labelled; the quadrants carry no verdicts.
    notes = [a.text for a in fig.layout.annotations]
    assert notes == ["league average"]


def test_scatter_reference_line_can_say_what_it_averages():
    fig = _scatter(average_label="average of these players")
    assert [a.text for a in fig.layout.annotations] == ["average of these players"]


def test_scatter_caps_the_labels_but_always_names_the_pick():
    fig = _scatter(highlight="T03", label_top=5)
    labelled = [t for tr in fig.data for t in tr.text if t]
    assert len(labelled) == 5
    assert "T03" in labelled
    # Unlabelled dots keep an empty label, so every dot still has a hover.
    assert len(fig.data[0].text) == 29


def test_scatter_labels_the_dots_furthest_from_the_average():
    df = _league()
    # Both stats run straight along the index, so the ends are furthest.
    df["dfn"] = [120.0 - i for i in range(30)]
    fig = _scatter(df, label_top=2)
    labelled = {t for tr in fig.data for t in tr.text if t}
    assert labelled == {"T00", "T29"}


def test_scatter_inverted_axis_is_reversed_and_says_so():
    fig = _scatter(invert=("dfn",), x_label="Offense", y_label="Defense")
    assert fig.layout.yaxis.autorange == "reversed"
    assert fig.layout.xaxis.autorange is None
    assert "reversed" in fig.layout.yaxis.title.text
    assert fig.layout.yaxis.title.text.startswith("Defense")
    assert fig.layout.xaxis.title.text == "Offense"
    both = _scatter(invert=("off", "dfn"))
    assert both.layout.xaxis.autorange == "reversed"
    assert "reversed" in both.layout.xaxis.title.text


def test_scatter_hover_has_the_team_both_values_and_both_ranks():
    df = _league()
    fig = _scatter(df, name_col="team_name", fmt=lambda key, v: f"{v:.1f}!")
    hover = fig.data[0].hovertext[3]
    assert "Team 3" in hover
    assert "103.0!" in hover
    assert f"#{df['dfn_rank'][3]} of 30" in hover
    assert f"#{df['off_rank'][3]} of 30" in hover
    assert fig.data[0].hovertemplate == "%{hovertext}<extra></extra>"


def test_scatter_without_rank_columns_hovers_values_only():
    df = _league().drop(columns=["off_rank", "dfn_rank"])
    hover = _scatter(df).data[0].hovertext[0]
    assert "#" not in hover and "T00" in hover


def test_scatter_skips_teams_missing_either_stat():
    df = _league()
    df.loc[0, "off"] = math.nan
    df.loc[1, "dfn"] = math.nan
    fig = _scatter(df)
    assert len(fig.data[0].x) == 28


def test_scatter_with_nothing_to_plot_is_a_sentence():
    df = _league()
    df["off"] = math.nan
    fig = _scatter(df)
    assert len(fig.data) == 0 and len(fig.layout.annotations) == 1


def test_scatter_of_a_stat_against_itself_still_draws():
    fig = viz_diagnosis.stat_scatter(
        _league(), "off", "off", "team_abbreviation", "team_abbreviation"
    )
    assert len(fig.data[0].x) == 30


def test_lower_is_better_comes_from_the_ranks():
    df = _league()
    assert viz_diagnosis.lower_is_better(df, "dfn") is True
    assert viz_diagnosis.lower_is_better(df, "off") is False
    assert viz_diagnosis.lower_is_better(df.drop(columns=["dfn_rank"]), "dfn") is False
    assert viz_diagnosis.lower_is_better(df.assign(off=math.nan), "off") is False


def test_scatter_rank_counts_come_from_the_ranking_pool_not_the_plotted_rows():
    # 2 of 30 teams lack "dfn": the 28 plotted still hover "of 30" for the
    # stat that is ranked across all 30.
    df = _league()
    df.loc[[0, 1], "dfn"] = math.nan
    df.loc[[0, 1], "dfn_rank"] = math.nan
    hover = _scatter(df).data[0].hovertext[5]
    assert "of 30" in hover.split("<br>")[1]
    # The stat that lacks values is ranked among the 28 that have one.
    assert "of 28" in hover.split("<br>")[2]


def test_scatter_draws_every_row_matching_the_highlight_in_the_pick_trace():
    df = _league()
    df.loc[4, "team_abbreviation"] = "T07"
    fig = _scatter(df, highlight="T07")
    pick = fig.data[1]
    assert len(pick.x) == 2
    assert sum(len(t.x) for t in fig.data) == 30


def _players(n: int = 40) -> pd.DataFrame:
    """n players on four teams, labelled by name, with no rank columns (the
    player frame has none)."""
    return pd.DataFrame(
        {
            "player": [f"Player {i:02d}" for i in range(n)],
            "team": [f"T{i % 4:02d}" for i in range(n)],
            "pts": [float(i) for i in range(n)],
            "ts": [50.0 + (i * 7) % 11 for i in range(n)],
            "gp": [30 + i for i in range(n)],
        }
    )


def _player_scatter(df=None, **kwargs):
    kwargs.setdefault("label_top", 12)
    return viz_diagnosis.stat_scatter(
        _players() if df is None else df,
        "pts",
        "ts",
        "player",
        "team",
        **kwargs,
    )


def test_scatter_highlights_on_another_column_than_the_label():
    fig = _player_scatter(highlight="T01", highlight_col="team")
    pick = fig.data[1]
    assert len(pick.x) == 10 and sum(len(t.x) for t in fig.data) == 40
    # Every one of the team's dots is the large outlined kind and named by
    # player, not by the column it was picked on.
    assert pick.marker.size > fig.data[0].marker.size
    assert set(pick.text) == {f"Player {i:02d}" for i in range(1, 40, 4)}
    assert "T01" not in set(fig.data[0].text)


def test_scatter_highlight_color_paints_every_highlighted_dot_one_colour():
    # Highlighted dots are picked on a column other than the colour one (a
    # traded player carries his last team's colour); a highlight colour
    # overrides that for the highlighted dots and nothing else.
    df = _players()
    df["team"] = ["OKC" if i % 4 == 0 else "BOS" if i % 4 == 1 else "LAL" for i in range(len(df))]
    df["picked"] = ["yes" if i % 4 in (0, 1) else "" for i in range(len(df))]
    unpainted = _player_scatter(df, highlight="yes", highlight_col="picked")
    assert len(set(unpainted.data[1].marker.color)) == 2
    painted = _player_scatter(
        df, highlight="yes", highlight_col="picked", highlight_color="#123456"
    )
    assert set(painted.data[1].marker.color) == {"#123456"}
    assert list(painted.data[0].marker.color) == list(unpainted.data[0].marker.color)


def test_scatter_highlight_defaults_to_the_label_column():
    fig = _player_scatter(highlight="Player 05")
    assert [list(t.text) for t in fig.data[1:]] == [["Player 05"]]


def test_scatter_names_every_highlighted_dot_past_the_label_cap():
    # Ten dots are picked and the cap is 4: the cap must not drop any of
    # them, and with the picks using it up no other dot is named.
    fig = _player_scatter(highlight="T02", highlight_col="team", label_top=4)
    assert all(fig.data[1].text)
    assert len([t for t in fig.data[1].text if t]) == 10
    assert not any(fig.data[0].text)


def test_scatter_spends_the_rest_of_the_cap_on_the_furthest_dots():
    fig = _player_scatter(highlight="T02", highlight_col="team", label_top=12)
    labelled = [t for tr in fig.data for t in tr.text if t]
    assert len(labelled) == 12
    assert len([t for t in fig.data[1].text if t]) == 10


def test_scatter_highlight_that_matches_nothing_has_one_trace():
    fig = _player_scatter(highlight="T99", highlight_col="team")
    assert len(fig.data) == 1


def test_scatter_hover_without_ranks_is_the_name_the_values_and_a_detail_line():
    df = _players()
    df["who"] = df["player"] + " (" + df["team"] + ")"
    df["games"] = df["gp"].astype(str) + " GP"
    fig = _player_scatter(df, name_col="who", detail_col="games", x_label="PTS", y_label="TS%")
    hover = fig.data[0].hovertext[3]
    assert hover.split("<br>") == [
        "<b>Player 03 (T03)</b>",
        "PTS 3.0",
        "TS% 60.0",
        "33 GP",
    ]
    assert "#" not in hover


def test_scatter_without_a_detail_column_has_no_extra_line():
    hover = _player_scatter().data[0].hovertext[3]
    assert len(hover.split("<br>")) == 3


# --- The game-by-game trend ---------------------------------------------------------


def _games(n: int = 8) -> pd.DataFrame:
    """n games, oldest first, in data.players.player_games' columns."""
    return pd.DataFrame(
        {
            "game_date": pd.date_range("2025-10-22", periods=n, freq="2D"),
            "opp": [f"T{i:02d}" for i in range(n)],
            "is_away": [i % 2 == 1 for i in range(n)],
            "pts": [10 + 2 * i for i in range(n)],
            "reb": [5] * n,
            "ast": list(range(n)),
            "tpm": [1] * n,
            "ts_pct": [50.0 + i for i in range(n)],
            "shot_poss": [10.0] * n,
            "plus_minus": [(-1) ** i * i for i in range(n)],
        }
    )


def test_trend_draws_a_bar_per_game_and_a_five_game_line():
    fig = viz_diagnosis.stat_trend(_games(), "PTS", season_avg=17.0)
    bars, line = fig.data[:2]
    assert bars.type == "bar" and list(bars.y) == [10, 12, 14, 16, 18, 20, 22, 24]
    # Hot (red) at or above his 17.0 season average, cold (blue) below.
    assert list(bars.marker.color) == [T.COLD] * 4 + [T.HOT] * 4
    # The line waits for five games behind it rather than calling one game
    # a 5-game average.
    assert [v != v for v in line.y[:4]] == [True] * 4
    assert list(line.y[4:]) == [14.0, 16.0, 18.0, 20.0]
    assert line.line.color == T.CHART.INK


def test_trend_under_five_games_has_bars_and_no_rolling_line():
    # Fewer than five games make no 5-game average; the bars and the season
    # average are the whole chart.
    fig = viz_diagnosis.stat_trend(_games(3), "PTS", season_avg=12.0)
    assert [t.name for t in fig.data] == ["Game", "season avg 12.0", "Above avg", "Below avg"]
    assert len(fig.layout.annotations) == 0


def test_trend_line_is_always_the_five_game_average():
    fig = viz_diagnosis.stat_trend(_games(5), "PTS", season_avg=14.0)
    assert fig.data[1].name == "5-game avg"
    assert list(fig.data[1].y[4:]) == [14.0]


def test_trend_title_names_the_stat():
    titles = {
        stat: viz_diagnosis.stat_trend(_games(), stat, season_avg=1.0).layout.title.text
        for stat in viz_diagnosis.GAME_STATS
    }
    assert "Points" in titles["PTS"] and "Assists" in titles["AST"]
    assert len(set(titles.values())) == len(viz_diagnosis.GAME_STATS)


def test_trend_has_a_dashed_line_at_the_season_average():
    fig = viz_diagnosis.stat_trend(_games(), "AST", season_avg=3.5)
    (shape,) = fig.layout.shapes
    assert shape.y0 == shape.y1 == 3.5 and shape.line.dash == "dash"
    # Named in the legend, by a trace with no points of its own.
    (key,) = [t for t in fig.data if t.name.startswith("season avg")]
    assert key.name == "season avg 3.5" and key.line.dash == "dash"


def test_trend_without_a_season_average_draws_no_reference_line():
    fig = viz_diagnosis.stat_trend(_games(), "TS%", season_avg=math.nan)
    assert len(fig.layout.shapes) == 0
    assert [t.name for t in fig.data] == ["Game", "5-game avg", "Above avg", "Below avg"]


def test_trend_true_shooting_averages_over_shot_volume():
    games = _games(5)
    games["ts_pct"] = [100.0, 50.0, 50.0, 50.0, 50.0]
    games["shot_poss"] = [1.0, 20.0, 20.0, 20.0, 20.0]  # one shot at 100%, then 80 at 50%
    line = viz_diagnosis.stat_trend(games, "TS%", season_avg=50.6).data[1]
    assert round(line.y[-1], 2) == round((100 * 1 + 50 * 80) / 81, 2)


def test_trend_skips_a_game_with_no_shots_rather_than_drawing_zero():
    games = _games(6)
    games.loc[2, ["ts_pct", "shot_poss"]] = [math.nan, 0.0]
    fig = viz_diagnosis.stat_trend(games, "TS%", season_avg=52.0)
    assert fig.data[0].y[2] != fig.data[0].y[2]  # NaN: no bar
    # The rolling line still runs, over the shots that were taken.
    assert fig.data[1].y[-1] == fig.data[1].y[-1]


def test_trend_plus_minus_bars_go_below_zero():
    fig = viz_diagnosis.stat_trend(_games(), "+/-", season_avg=0.5)
    assert min(fig.data[0].y) < 0


def test_trend_hover_names_the_opponent():
    fig = viz_diagnosis.stat_trend(_games(3), "REB", season_avg=5.0)
    assert list(fig.data[0].customdata) == ["vs T00", "@ T01", "vs T02"]


def test_trend_with_no_games_is_a_sentence():
    fig = viz_diagnosis.stat_trend(_games().iloc[0:0], "PTS", season_avg=math.nan)
    assert len(fig.data) == 0 and len(fig.layout.annotations) == 1


def test_trend_legend_names_the_hot_and_cold_colours_not_the_bars():
    fig = viz_diagnosis.stat_trend(_games(), "PTS", season_avg=17.0)
    assert fig.data[0].showlegend is False
    keys = {t.name: t.marker.color for t in fig.data if t.name in ("Above avg", "Below avg")}
    assert keys == {"Above avg": T.HOT, "Below avg": T.COLD}
    # The keys share the bars' slots without pushing them aside.
    assert fig.layout.barmode == "overlay"


def test_hot_and_cold_split_at_the_average_and_fall_back_to_the_mean():
    values = pd.Series([4.0, 5.0, 6.0, math.nan])
    assert viz.hot_cold_colors(values, 5.0) == [T.COLD, T.HOT, T.HOT, T.COLD]
    # No season average: the games' own mean (5.0) splits them.
    assert viz.hot_cold_colors(values, math.nan) == [T.COLD, T.HOT, T.HOT, T.COLD]


def test_hot_and_cold_are_the_diverging_pair_not_the_status_colours():
    assert (T.HOT, T.COLD) == (T.DIVERGE_NEG, T.DIVERGE_POS)
    assert {T.HOT, T.COLD}.isdisjoint({T.GOOD, T.CRITICAL})


def _seasons() -> pd.DataFrame:
    """Three seasons in data.players.player_season_breakdown's columns."""
    return pd.DataFrame(
        {
            "season": ["2022-23", "2023-24", "2024-25"],
            "team": ["SAS", "SAS", "SAS"],
            "gp": [50, 50, 50],
            "pts": [10.0, 20.0, 30.0],
            "ts_pct": [50.0, 60.0, 55.0],
        }
    )


def test_career_trend_colours_seasons_against_the_whole_career_average():
    fig = viz.career_trend(_seasons(), "pts", "PTS")
    bars, line = fig.data[:2]
    # Career average 20.0: the first season is cold, the other two hot.
    assert list(bars.marker.color) == [T.COLD, T.HOT, T.HOT]
    assert bars.showlegend is False and line.line.color == T.CHART.INK
    assert [t.name for t in fig.data[2:]] == ["Above career avg", "Below career avg"]


def test_career_trend_as_rate_colours_its_dots_the_same_way():
    fig = viz.career_trend(_seasons(), "ts_pct", "TS%", as_rate=True)
    dots = fig.data[0]
    assert dots.mode == "markers"
    # Career average 55.0: the 55.0 season sits on it and counts as hot.
    assert list(dots.marker.color) == [T.COLD, T.HOT, T.HOT]
    assert [t.mode for t in fig.data[2:]] == ["markers", "markers"]


def test_bars_have_square_ends():
    # The site's look is sharp-cornered (theme RADIUS, baseRadius 2px);
    # no chart rounds its bars.
    import pathlib

    for name in ("viz.py", "viz_diagnosis.py"):
        source = (pathlib.Path(viz.__file__).parent / name).read_text(encoding="utf-8")
        assert "cornerradius" not in source, name
