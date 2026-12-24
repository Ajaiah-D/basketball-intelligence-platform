"""The Games page (dashboard/views/games/day.py), rendered with AppTest: the
day it opens on, the arrows and the calendar, one team's season, and what
the web address carries.

"Today" is injected (monkeypatching day.today), so nothing here depends on
the date the tests run. The calendar's counts are checked against the real
2026-27 schedule, which the CI fixtures carry; finished and upcoming games
come from conftest's synthetic schedule_warehouse, since the real 2026-27
games turn from upcoming to final as the season goes on.
"""

import re
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard.lib import cards, nav
from dashboard.lib.data import schedule as schedule_data
from dashboard.lib.state import GAMES_FROM_KEY, SEASON_KEY
from dashboard.views.games import day as page
from dashboard.views.games import flags

# The sidebar box from dashboard/app.py, then the page.
SCRIPT = """
import streamlit as st
from dashboard.lib.data import seasons
from dashboard.views import games
with st.sidebar:
    st.selectbox("Season", seasons.seasons(), key="season")
games.render()
"""

# Without the box: the CI fixtures hold 2026-27's schedule but none of its games,
# so the box doesn't list it and the page works the season out from the date.
BARE_SCRIPT = "from dashboard.views import games\ngames.render()"

REAL_SEASON = "2026-27"
SYNTHETIC_SEASON = "2030-31"  # conftest's schedule_warehouse
PRIOR_SEASON = "2029-30"  # scheduled too, with one game
UNSCHEDULED_SEASON = "2028-29"  # in the sidebar's list, not in the schedule


def _app(
    monkeypatch,
    today: date,
    query: dict | None = None,
    season: str | None = None,
    script: str = SCRIPT,
    **state,
) -> AppTest:
    monkeypatch.setattr(page, "today", lambda: today)
    at = AppTest.from_string(script, default_timeout=60)
    if season:
        at.session_state[SEASON_KEY] = season
    for key, value in state.items():
        at.session_state[key] = value
    for key, value in (query or {}).items():
        at.query_params[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def _day_button(at: AppTest, day: date):
    return at.button(key=f"sched_day_{day.isoformat()}")


def _label(at: AppTest, day: date) -> str:
    """A day button's label as it reads on screen: the italic detail is
    drawn after a middle dot (theme.py's calendar CSS)."""
    return page.plain_label(_day_button(at, day).label)


def _day_keys(at: AppTest) -> list[str]:
    return [b.key for b in at.button if b.key and b.key.startswith("sched_day_")]


def _text(at: AppTest) -> str:
    """Every markdown block's and caption's text, HTML tags dropped."""
    blocks = [m.value for m in at.markdown] + [c.value for c in at.caption]
    return re.sub(r"<[^>]+>", "", " ".join(blocks))


def _cards(at: AppTest) -> list[str]:
    return [b.key.removeprefix("open_game_") for b in at.button if "open_game_" in b.key]


def _click(at: AppTest, key: str) -> None:
    at.button(key=key).click().run()
    assert not at.exception, at.exception


# --- The day it opens on ---------------------------------------------------------------


def test_it_opens_on_today_and_only_today(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20))
    assert "Today · Sun, Oct 20" in _text(at)
    assert _cards(at) == ["0023000001"]
    assert "Abe Able 30" in _text(at)
    # Nothing to go back to, and no address needed.
    assert "games_today" not in [b.key for b in at.button]
    assert "day" not in at.query_params


def test_a_day_off_today_shows_the_last_results_and_the_next_games(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 23))
    text = _text(at)
    assert "No games today." in text and "Last night" in text
    assert _cards(at) == ["0023000003", "0023000002"]
    assert "Next games: Fri, Oct 25" in text and "7:00 PM ET" in text
    # Two nights ago isn't last night.
    at = _app(monkeypatch, date(2030, 10, 24))
    assert "Last games: Tue, Oct 22" in _text(at) and "Last night" not in _text(at)


def test_another_empty_day_just_says_so(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20))
    _click(at, "games_next_day")
    assert "No games on this day." in _text(at)
    assert not _cards(at)


def test_out_of_season_it_opens_on_the_first_day(con, monkeypatch):
    # August, before opening night: the coming season, from its first day.
    at = _app(monkeypatch, date(2026, 8, 15), script=BARE_SCRIPT)
    assert REAL_SEASON in _text(at)
    assert "Tuesday, October 20" in _text(at)
    assert at.button(key="games_prev_day").disabled
    assert "games_today" not in [b.key for b in at.button]


def test_once_a_season_is_over_it_opens_on_its_last_day():
    first, last = date(2026, 10, 20), date(2027, 4, 11)
    assert page.default_day(first, last, date(2027, 7, 1)) == last
    assert page.default_day(first, last, date(2026, 12, 24)) == date(2026, 12, 24)


# --- Moving ----------------------------------------------------------------------------


def test_the_arrows_step_a_day_and_today_returns(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20))
    assert at.button(key="games_prev_day").disabled  # opening day
    _click(at, "games_next_day")
    _click(at, "games_next_day")
    assert at.query_params["day"] == "2030-10-22"
    assert _cards(at) == ["0023000003", "0023000002"]
    # The neutral-site game, scored from the schedule's home side.
    assert "Eli Eck 22" in _text(at)
    _click(at, "games_today")
    assert "day" not in at.query_params
    assert _cards(at) == ["0023000001"]


def test_a_day_in_the_address_opens_that_day(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20), query={"day": "2030-10-22"})
    assert "Tuesday, October 22" in _text(at)
    # Not a day, or not one of this season's: today.
    for bad in ("soon", "1999-01-01"):
        at = _app(monkeypatch, date(2030, 10, 20), query={"day": bad})
        assert "Today · Sun, Oct 20" in _text(at)


def test_the_calendar_opens_picks_a_day_and_closes(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20))
    assert not _day_keys(at)
    _click(at, "games_calendar_button")
    assert _label(at, date(2030, 10, 22)) == "22 · 2 games"
    assert _day_button(at, date(2030, 10, 20)).label.startswith(page.TODAY_MARK)
    assert _day_button(at, date(2030, 10, 20)).proto.type == "primary"
    assert _day_button(at, date(2030, 10, 19)).disabled  # before the season
    _click(at, "sched_day_2030-10-22")
    assert not _day_keys(at)
    assert at.query_params["day"] == "2030-10-22"


def test_october_2026_has_the_right_counts(con, monkeypatch):
    at = _app(monkeypatch, date(2026, 10, 28), script=BARE_SCRIPT)
    _click(at, "games_calendar_button")
    assert "October 2026" in _text(at)
    counts = schedule_data.month_counts(REAL_SEASON, 2026, 10)
    # Every October day has a button, and no other day does.
    assert _day_keys(at) == [f"sched_day_2026-10-{d:02d}" for d in range(1, 32)]
    for d in range(1, 32):
        day = date(2026, 10, d)
        label = _label(at, day).removeprefix(page.TODAY_MARK)
        n = counts.get(day, 0)
        assert label == (f"{d}" if n == 0 else f"{d} · {n} game{'s' if n != 1 else ''}")
    # Known days, written out rather than read back from month_counts.
    assert _label(at, date(2026, 10, 20)) == "20 · 3 games"
    assert _label(at, date(2026, 10, 21)) == "21 · 11 games"


def test_the_month_arrows_stop_at_the_seasons_ends(con, monkeypatch):
    at = _app(monkeypatch, date(2026, 10, 28), script=BARE_SCRIPT)
    _click(at, "games_calendar_button")
    assert at.button(key="sched_prev").disabled
    last = schedule_data.schedule_seasons().set_index("season").loc[REAL_SEASON, "last_day"]
    for _ in range(12):
        if at.button(key="sched_next").disabled:
            break
        _click(at, "sched_next")
    assert f"{last:%B %Y}" in _text(at)
    assert not at.button(key="sched_prev").disabled


# --- Games to come ----------------------------------------------------------------------


def test_an_upcoming_game_shows_the_tipoff_and_the_models_pick(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20), query={"day": "2030-10-25"})
    text = _text(at)
    assert "7:00 PM ET" in text and "Model pick: BOS" in text
    assert "MIA35%" in text and "BOS65%" in text  # the away side first
    assert not _cards(at)  # nothing to open yet


def test_a_toss_up_names_no_pick_and_no_prediction_shows_no_chances():
    game = {"away": "DEN", "home": "GSW", "head": "10:30 PM ET"}
    close = cards.upcoming_card(SimpleNamespace(**game, win_probability=0.476))
    assert "Toss-up" in close and "52%" in close and "48%" in close
    assert "Model pick" not in close and 'pick"' not in close
    assert "%" not in cards.upcoming_card(SimpleNamespace(**game, win_probability=None))


def test_a_past_game_without_a_result_is_pending_not_upcoming(schedule_warehouse, monkeypatch):
    # The 25th was scheduled, has a model pick, and never got a result.
    at = _app(monkeypatch, date(2030, 10, 28), query={"day": "2030-10-25"})
    assert "Result pending" in _text(at) and "7:00 PM ET" not in _text(at)
    assert "Model pick: BOS" in _text(at)


# --- Opening a game, and coming back -----------------------------------------------------


@pytest.mark.parametrize(
    ("query", "game", "origin"),
    [
        ({}, "0023000001", {"label": "Games", "page": "games", "query": {}}),
        (
            {"day": "2030-10-22"},
            "0023000002",
            {"label": "Tue, Oct 22", "page": "games", "query": {"day": "2030-10-22"}},
        ),
        (
            {"team": "NYK"},
            "0023000001",
            {"label": "NYK", "page": "games", "query": {"team": "NYK"}},
        ),
    ],
)
def test_a_card_opens_its_game_and_notes_the_way_back(
    schedule_warehouse, monkeypatch, query, game, origin
):
    sent: list = []
    monkeypatch.setattr(nav, "_PAGES", {"game": "game-page"})
    monkeypatch.setattr(
        st, "switch_page", lambda p, query_params=None: sent.append((p, query_params))
    )
    at = _app(monkeypatch, date(2030, 10, 20), query=query)
    _click(at, f"open_game_{game}")
    assert sent[0] == ("game-page", {"id": game})
    assert at.session_state[GAMES_FROM_KEY] == origin


def test_the_browsers_back_returns_to_the_day_too(schedule_warehouse, monkeypatch):
    # Streamlit leaves the game's ?id= on the page it goes back to.
    origin = {"label": "Tue, Oct 22", "page": "games", "query": {"day": "2030-10-22"}}
    at = _app(
        monkeypatch, date(2030, 10, 20), query={"id": "0023000002"}, **{GAMES_FROM_KEY: origin}
    )
    assert "Tuesday, October 22" in _text(at)
    assert "id" not in at.query_params


# --- One team ----------------------------------------------------------------------------


def test_a_team_shows_its_season_whatever_the_day(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20))
    at.selectbox(key=page.TEAM_BOX_KEY).select("BOS").run()
    assert not at.exception, at.exception
    assert at.query_params["team"] == "BOS"
    text = _text(at)
    assert "BOS · 1-1" in text
    assert _cards(at) == ["0023000002", "0023000001"]  # newest first
    assert "Tue, Oct 22 · L · 1-1" in text and "Sun, Oct 20 · W · 1-0" in text
    assert "vs MIA" in text and "7:00 PM ET" in text and "BOS 65%" in text
    assert "games_next_day" not in [b.key for b in at.button]
    at.selectbox(key=page.TEAM_BOX_KEY).select(page.ALL_TEAMS).run()
    assert "team" not in at.query_params and "Today" in _text(at)


def test_past_games_without_results_are_pending_in_the_team_season_too(
    schedule_warehouse, monkeypatch
):
    at = _app(monkeypatch, date(2030, 11, 5), query={"team": "BOS"})
    # The 25th (no result) and the 2 Nov game recorded 0-0; neither reads as a tip-off.
    assert _text(at).count("Result pending") == 2
    assert "PM ET" not in _text(at)


def test_a_team_the_season_lacks_falls_back_to_all_teams(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20), query={"team": "ZZZ"})
    assert at.selectbox(key=page.TEAM_BOX_KEY).value == page.ALL_TEAMS


@pytest.mark.full_warehouse
def test_a_long_season_is_drawn_a_page_at_a_time(con, monkeypatch):
    at = _app(monkeypatch, date(2026, 10, 28), query={"team": "BOS"}, season="1995-96")
    assert len(_cards(at)) == page.PAGE_SIZE
    _click(at, "games_more")
    assert len(_cards(at)) == 2 * page.PAGE_SIZE


# --- The season: the box's, with one caption when it has no games -----------------------


@pytest.mark.full_warehouse
def test_a_season_before_the_published_schedule_works_from_results(con, monkeypatch):
    at = _app(monkeypatch, date(2026, 12, 24), season="1995-96")
    assert "1995-96" in _text(at) and "Sunday, April 21" in _text(at)
    assert _cards(at)


def test_changing_the_season_box_changes_the_page(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20), season=PRIOR_SEASON)
    assert PRIOR_SEASON in _text(at) and "Tuesday, October 23" in _text(at)
    at.selectbox(key="season").select(SYNTHETIC_SEASON).run()
    assert not at.exception, at.exception
    assert "Today · Sun, Oct 20" in _text(at)


def test_a_season_without_games_shows_the_default_with_one_caption(schedule_warehouse, monkeypatch):
    at = _app(monkeypatch, date(2030, 10, 20), season=UNSCHEDULED_SEASON)
    caption = f"No games for {UNSCHEDULED_SEASON}; showing {SYNTHETIC_SEASON}."
    assert [c.value for c in at.caption if "showing" in c.value] == [caption]
    chip = next(m.value for m in at.markdown if m.value.startswith("## Games"))
    assert SYNTHETIC_SEASON in chip and UNSCHEDULED_SEASON not in chip
    # Between the two seasons, the next to start; before both, the earlier.
    at = _app(monkeypatch, date(2030, 1, 5), season=UNSCHEDULED_SEASON)
    assert SYNTHETIC_SEASON in _text(at)
    at = _app(monkeypatch, date(2029, 8, 1), season=UNSCHEDULED_SEASON)
    assert "Tuesday, October 23" in _text(at)


def test_no_schedule_tables_is_one_notice(tmp_warehouse_without_marts, monkeypatch):
    monkeypatch.setattr(page, "today", lambda: date(2026, 10, 28))
    at = AppTest.from_string("from dashboard.views import games\ngames.render()")
    at.run()
    assert not at.exception, at.exception
    assert len(at.info) == 1
    assert not at.button


# --- Scouting flags -----------------------------------------------------------------------


def _flag_games():
    return pd.DataFrame(
        {
            "game_id": ["g1", "g2"],
            "home": ["USA", "AAA"],
            "away": ["THM", "BBB"],
            "home_id": [1, 3],
            "away_id": [2, 4],
        }
    )


def _flag_style():
    """THM (2) run transition 20 a game at 1.00, league 0.90; USA (1) allow
    1.00, league 0.925. Nothing else lines up."""
    rows = []
    for team, off_vol, off_games, off_ppp, allowed in (
        (1, 300.0, 28, 0.9, 1.0),
        (2, 600.0, 30, 1.0, 0.9),
        (3, 300.0, 30, 0.8, 0.9),
        (4, 300.0, 30, 0.8, 0.9),
    ):
        for side, vol, games, eff in (
            ("offense", off_vol, off_games, off_ppp),
            ("defense", 300.0, off_games, allowed),
        ):
            rows.append(
                {
                    "team_id": team,
                    "side": side,
                    "skill_group": "play_type",
                    "skill": "transition",
                    "volume": vol,
                    "games": games,
                    "efficiency": eff,
                }
            )
    return pd.DataFrame(rows)


def test_flag_table_keeps_the_days_order_and_lists_quiet_games():
    from dashboard.lib import scouting as sc

    found = sc.slate_flags(_flag_style(), _flag_games())
    rows, quiet = flags.flag_table(found, _flag_games())
    assert len(rows) == 1
    r = rows.iloc[0]
    assert bool(r["first"])
    assert "THM @ USA" in r["game"]
    assert "<b>THM</b> Transition" in r["play"]
    assert r["runs"] == "20.0"
    assert r["scores"].startswith("1.00") and "league 0.90" in r["scores"]
    assert "<b>USA</b> 1.00" in r["allowed"] and "+0.07" in r["allowed"]
    assert quiet == ["BBB @ AAA"]


def test_the_day_view_shows_scouting_flags_as_a_table(monkeypatch):
    from dashboard.lib.data import scouting as scouting_data

    monkeypatch.setattr(scouting_data, "scouting_available", lambda: True)
    monkeypatch.setattr(scouting_data, "team_style", lambda season: _flag_style())
    shown: list[str] = []
    monkeypatch.setattr(st, "markdown", lambda body, **kw: shown.append(body))
    monkeypatch.setattr(st, "caption", lambda body, **kw: shown.append(body))
    flags.scouting_flags(_flag_games(), "2026-27")
    text = "\n".join(shown)
    assert flags.FLAGS_HEAD in text
    assert 'class="bip-table bip-flags"' in text
    assert "THM @ USA" in text and "league 0.90" in text
    assert "No flags: BBB @ AAA" in text
    assert flags.FLAGS_CAPTION in text
    assert " will " not in text.lower()


def test_the_day_view_skips_scouting_flags_before_scouting_seasons(monkeypatch):
    shown: list[str] = []
    monkeypatch.setattr(st, "markdown", lambda body, **kw: shown.append(body))
    flags.scouting_flags(_flag_games(), "2023-24")
    assert shown == []


def test_a_day_with_nothing_lining_up_says_so(monkeypatch):
    from dashboard.lib.data import scouting as scouting_data

    style = _flag_style()
    style.loc[style["team_id"] == 1, "efficiency"] = 0.5  # USA no longer leaks
    monkeypatch.setattr(scouting_data, "scouting_available", lambda: True)
    monkeypatch.setattr(scouting_data, "team_style", lambda season: style)
    shown: list[str] = []
    monkeypatch.setattr(st, "markdown", lambda body, **kw: shown.append(body))
    monkeypatch.setattr(st, "caption", lambda body, **kw: shown.append(body))
    flags.scouting_flags(_flag_games(), "2026-27")
    assert flags.FLAGS_NONE in shown
    assert not any(s.startswith("No flags:") for s in shown)
