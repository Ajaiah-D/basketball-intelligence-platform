"""The Games page: a day's games, today's unless another is picked.

Finished games are cards that open; games to come show the tip-off, the
model's pick and the scouting flags. The arrows step a day, the calendar
jumps to any, and a team shows that team's whole season instead. A day off
today shows the last results and the next games, so the page is never blank.

The day and the team are in the web address (/games?day=2026-12-23,
/games?team=NYK), so a day can be shared, Back returns to it, and "Games" in
the bar, which carries neither, always leads to today.

The season is the season box's. When there are no games for it, the page
shows the season under way (or the next to start) and says so in a caption.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from core.fmt import matchup as opponent_label
from dashboard.lib import glossary, matchup, nav, tables
from dashboard.lib import theme as T
from dashboard.lib.cards import game_grid
from dashboard.lib.data import core as data_core
from dashboard.lib.data import schedule as sched
from dashboard.lib.state import GAMES_FROM_KEY, SEASON_KEY
from dashboard.lib.tables import Col
from dashboard.views.games.flags import scouting_flags

DAY_PARAM = "day"
TEAM_PARAM = "team"
TEAM_BOX_KEY = "games_team_box"
CALENDAR_KEY = "games_calendar"  # whether the calendar is open
MONTH_KEY = "games_month"  # the first of the month it shows
SHOWN_KEY = "games_shown"  # how many of a team's results are drawn
PAGE_SIZE = 24
COMING_UP = 5  # a team's next games shown before "the rest"

ALL_TEAMS = "All teams"
TBD = "TBD"  # a team not yet known
PENDING = "Result pending"  # a game before today that has no result yet
TODAY_MARK = "● "
WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
_CALENDAR = calendar.Calendar(firstweekday=calendar.SUNDAY)
_TABLES = (
    "main_staging.stg_schedule",
    "main_marts.fct_team_game",
    "main_staging.stg_player_game_logs",
)


def today() -> date:
    """Today on the league's clock (US Eastern), which is how the schedule
    dates its games. A function, so tests can fix the date."""
    return datetime.now(matchup.EASTERN).date()


def default_season(spans: pd.DataFrame, on: date) -> str:
    """The season under way on `on`, or the next one to start; the newest
    when every season has ended. `spans` is schedule_seasons()."""
    # Oldest first.
    for season, last_day in zip(spans["season"][::-1], spans["last_day"][::-1], strict=True):
        if last_day >= on:
            return str(season)
    return str(spans["season"].iloc[0])


def month_start(day: date) -> date:
    return day.replace(day=1)


def shift_month(first: date, months: int) -> date:
    index = first.year * 12 + first.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def day_label(day: date, detail: str, is_today: bool) -> str:
    """A calendar button's label: the day number, then `detail` ("12 games",
    "vs BOS") in italics, which theme.py's calendar CSS draws after a
    middle dot on a wide screen and as a small second line on a phone."""
    label = f"{day.day} *{detail}*" if detail else f"{day.day}"
    return f"{TODAY_MARK}{label}" if is_today else label


def plain_label(label: str) -> str:
    """day_label as it reads on a wide screen: '23 · 12 games'."""
    return label.replace(" *", " · ").replace("*", "")


def tip_or_pending(tipoff_utc, game_day: date, now: date) -> str:
    """The tip-off time of a game still to come; PENDING for one on an
    earlier day that has no result (postponed, cancelled, or not yet
    refreshed), which a time would wrongly show as upcoming."""
    return PENDING if game_day < now else matchup.tipoff_label(tipoff_utc)


def default_day(first: date, last: date, on: date) -> date:
    """`on` during the season, else the season's nearest day: opening night
    before it starts, its last day once it is over."""
    return min(max(on, first), last)


def asked_day(first: date, last: date) -> date | None:
    """The day in the web address, or None when it has none in this season."""
    try:
        day = date.fromisoformat(st.query_params.get(DAY_PARAM, ""))
    except ValueError:
        return None
    return day if first <= day <= last else None


def _short_day(day: date) -> str:
    return f"{day:%a, %b} {day.day}"


def _games(n: int) -> str:
    return f"{n} game{'' if n == 1 else 's'}"


# --- State ------------------------------------------------------------------------


def _season_to_show(spans: pd.DataFrame) -> str:
    """The season box's season when it has games, else the season under way or
    next to start."""
    chosen = st.session_state.get(SEASON_KEY)
    if chosen in spans["season"].tolist():
        return str(chosen)
    return default_season(spans, today())


def _returned_from_a_game() -> None:
    """The browser's own Back, from a game: Streamlit brings the page back but
    leaves the game's address (?id=...) on it. Put back the day or team the
    game was opened from."""
    if st.query_params.pop(nav.GAME_PARAM, None) is None:
        return
    origin = st.session_state.get(GAMES_FROM_KEY)
    if origin and origin["page"] == "games":
        st.query_params.from_dict(origin["query"])


def _set_day(day: date, home: date) -> None:
    """Show `day`; the page's own default (`home`) needs no address."""
    st.session_state[CALENDAR_KEY] = False
    if day == home:
        st.query_params.pop(DAY_PARAM, None)
    else:
        st.query_params[DAY_PARAM] = day.isoformat()


def _set_team() -> None:
    st.session_state.pop(SHOWN_KEY, None)
    team = st.session_state[TEAM_BOX_KEY]
    if team == ALL_TEAMS:
        st.query_params.pop(TEAM_PARAM, None)
    else:
        st.query_params[TEAM_PARAM] = team


def _toggle_calendar(day: date) -> None:
    st.session_state[CALENDAR_KEY] = not st.session_state.get(CALENDAR_KEY)
    st.session_state[MONTH_KEY] = month_start(day)


def _set_month(month: date) -> None:
    st.session_state[MONTH_KEY] = month


def _show_more() -> None:
    st.session_state[SHOWN_KEY] = st.session_state.get(SHOWN_KEY, PAGE_SIZE) + PAGE_SIZE


# --- The day ----------------------------------------------------------------------


def _day_bar(day: date, home: date, first: date, last: date, now: date) -> None:
    with st.container(key="games_step", horizontal=True, vertical_alignment="center", wrap=False):
        st.button(
            "◀",
            key="games_prev_day",
            disabled=day <= first,
            on_click=_set_day,
            args=(day - timedelta(days=1), home),
            help="Previous day",
        )
        mark = '<span class="now">Today</span> · ' if day == now else ""
        name = f"{day:%a, %b} {day.day}" if day == now else f"{day:%A, %B} {day.day}"
        st.markdown(
            f'<div class="bip-day">{mark}{name}</div>', unsafe_allow_html=True, width="content"
        )
        st.button(
            "▶",
            key="games_next_day",
            disabled=day >= last,
            on_click=_set_day,
            args=(day + timedelta(days=1), home),
            help="Next day",
        )
    st.button(
        "Hide calendar" if st.session_state.get(CALENDAR_KEY) else "Calendar",
        key="games_calendar_button",
        icon=":material/calendar_month:",
        on_click=_toggle_calendar,
        args=(day,),
    )
    if day != now and home == now:
        st.button("Today", key="games_today", on_click=_set_day, args=(now, home))


def _month_nav(month: date, first: date, last: date) -> None:
    with st.container(
        key="sched_monthnav", horizontal=True, vertical_alignment="center", wrap=False
    ):
        st.button(
            "◀",
            key="sched_prev",
            disabled=month <= first,
            on_click=_set_month,
            args=(shift_month(month, -1),),
            help="Previous month",
        )
        st.markdown(
            f'<div class="bip-sched-month">{month:%B %Y}</div>',
            unsafe_allow_html=True,
            width="content",
        )
        st.button(
            "▶",
            key="sched_next",
            disabled=month >= last,
            on_click=_set_month,
            args=(shift_month(month, 1),),
            help="Next month",
        )


def _calendar(season: str, selected: date, home: date, first: date, last: date, now: date) -> None:
    """A month as a grid, Sunday first. Each day is a button that shows it."""
    month = st.session_state.get(MONTH_KEY)
    if not isinstance(month, date) or not month_start(first) <= month <= month_start(last):
        month = month_start(selected)
    counts = sched.month_counts(season, month.year, month.month)
    _month_nav(month, month_start(first), month_start(last))
    with st.container(key="sched_cal"):
        # wrap=False: seven columns stay one row on a phone instead of stacking.
        for col, name in zip(st.columns(7, wrap=False), WEEKDAYS, strict=True):
            col.markdown(f'<div class="bip-sched-wd">{name}</div>', unsafe_allow_html=True)
        for week in _CALENDAR.monthdatescalendar(month.year, month.month):
            for col, day in zip(st.columns(7, wrap=False), week, strict=True):
                if day.month != month.month:
                    continue
                n = counts.get(day, 0)
                col.button(
                    day_label(day, _games(n) if n else "", day == now),
                    key=f"sched_day_{day.isoformat()}",
                    type="primary" if day == selected else "secondary",
                    disabled=not first <= day <= last,
                    on_click=_set_day,
                    args=(day, home),
                    width="stretch",
                    wrap=True,
                )


def _head(text: str, term: str) -> None:
    st.markdown(
        f'<div class="bip-sched-head">{text}{T.tip(glossary.TERMS[term])}</div>',
        unsafe_allow_html=True,
    )


def _cards(games: pd.DataFrame, day: date, now: date, back: tuple[str, dict[str, str]]) -> None:
    """One day's games: the finished ones, then those to come."""
    games = games.rename(columns={"home_points": "home_pts", "away_points": "away_pts"})
    final = games["is_final"].astype(bool)
    done, coming = games[final], games[~final]
    label, query = back
    if not done.empty:
        _head("Final · top scorer", "Top scorer")
        foot = [
            "" if tables.is_missing(name) else f"{name} {int(pts)}"
            for name, pts in zip(done["top_scorer"], done["top_points"], strict=True)
        ]
        game_grid(done.assign(head="Final", foot=foot), f"done_{day:%m%d}", label, "games", **query)
    if not coming.empty:
        _head("Tip-off · the model's chance for each team", "Model pick")
        cards = coming.assign(
            head=[tip_or_pending(t, day, now) for t in coming["tipoff_utc"]],
        )
        game_grid(cards, f"next_{day:%m%d}", label, "games", **query)


def _day_view(games: pd.DataFrame, day: date, season: str, now: date, home: date) -> None:
    back = ("Games", {}) if day == home else (_short_day(day), {DAY_PARAM: day.isoformat()})
    on = games["game_date"].dt.date
    mine = games[on == day]
    if not mine.empty:
        _cards(mine, day, now, back)
        coming = mine[~mine["is_final"].astype(bool)]
        if not coming.empty and day >= now:
            with st.container(key="games_flags"):
                scouting_flags(coming, season)
        return
    if day != now:
        st.markdown("No games on this day.")
        return
    st.markdown("No games today.")
    before, after = on[on < now], on[on > now]
    if not before.empty:
        d = before.max()
        yesterday = d == now - timedelta(days=1)
        st.markdown(f"#### {'Last night' if yesterday else f'Last games: {_short_day(d)}'}")
        _cards(games[on == d], d, now, back)
    if not after.empty:
        d = after.min()
        st.markdown(f"#### Next games: {_short_day(d)}")
        _cards(games[on == d], d, now, back)


# --- One team ---------------------------------------------------------------------


def _coming_table(games: pd.DataFrame, team: str, now: date) -> None:
    days = [pd.Timestamp(d).date() for d in games["game_date"]]
    rows = pd.DataFrame(
        {
            "day": [_short_day(d) for d in days],
            "opp": [
                opponent_label(not home, opp)
                for home, opp in zip(games["is_home"], games["opponent"], strict=True)
            ],
            "tip": [
                tip_or_pending(t, d, now) for t, d in zip(games["tipoff_utc"], days, strict=True)
            ],
            "pick": [
                matchup.pick_html(a, h, p)
                for a, h, p in zip(
                    games["away"], games["home"], games["win_probability"], strict=True
                )
            ],
        }
    )
    cols = [
        Col("day", "Date", left=True),
        Col("opp", "Opponent", left=True),
        # Before the tip-off, so a phone shows it without scrolling sideways.
        Col("pick", "Model pick", fmt=str, left=True, help=glossary.TERMS["Model pick"]),
        Col("tip", "Tip-off", left=True),
    ]
    st.markdown(tables.html_table(rows, cols), unsafe_allow_html=True)


def _team_view(season: str, team: str, now: date) -> None:
    games = sched.team_schedule(season, team)
    final = games["is_final"].astype(bool)
    done, coming = games[final].iloc[::-1], games[~final]
    record = f" · {done['record'].iloc[0]}" if len(done) else ""
    st.markdown(f"#### {team}{record}")
    if not coming.empty:
        with st.container(key="games_coming"):
            _coming_table(coming.head(COMING_UP), team, now)
            if len(coming) > COMING_UP:
                with st.expander(f"The rest of the schedule ({_games(len(coming) - COMING_UP)})"):
                    _coming_table(coming.iloc[COMING_UP:], team, now)
    if done.empty:
        return
    shown = st.session_state.get(SHOWN_KEY, PAGE_SIZE)
    page = done.head(shown).rename(columns={"home_points": "home_pts", "away_points": "away_pts"})
    head = [
        f"{_short_day(pd.Timestamp(d).date())} · {res[:1]} · {rec}"
        for d, res, rec in zip(page["game_date"], page["result"], page["record"], strict=True)
    ]
    _head("Results, newest first · record after the game", "Record")
    game_grid(page.assign(head=head), "team", team, "games", **{TEAM_PARAM: team})
    if len(done) > shown:
        st.button("Show more games", key="games_more", on_click=_show_more)


# --- Page -------------------------------------------------------------------------


def render() -> None:
    _returned_from_a_game()
    if not data_core.objects_exist(*_TABLES):
        st.markdown("## Games")
        st.info("This warehouse has no games yet; they arrive with the next data refresh.")
        return
    spans = sched.schedule_seasons()
    if spans.empty:
        st.markdown("## Games")
        st.info("No games have been played or scheduled yet.")
        return

    season = _season_to_show(spans)
    span = spans[spans["season"] == season].iloc[0]
    first, last = span["first_day"], span["last_day"]
    games = sched.schedule(season)
    teams = [ALL_TEAMS, *sorted(set(games["home"].dropna()) | set(games["away"].dropna()))]
    # NBA Cup knockout games are scheduled before their teams are known.
    games[["home", "away"]] = games[["home", "away"]].fillna(TBD)
    now = today()
    home = default_day(first, last, now)
    day = asked_day(first, last) or home

    st.markdown(f"## Games &nbsp;{T.chip(season)}", unsafe_allow_html=True)
    chosen = st.session_state.get(SEASON_KEY)
    if chosen and chosen != season:
        st.caption(f"No games for {chosen}; showing {season}.")

    # The address decides the team; the box only writes to it.
    team = st.query_params.get(TEAM_PARAM, ALL_TEAMS)
    team = team if team in teams else ALL_TEAMS
    st.session_state[TEAM_BOX_KEY] = team
    with st.container(horizontal=True, vertical_alignment="center"):
        if team == ALL_TEAMS:
            _day_bar(day, home, first, last, now)
        st.selectbox(
            "Team",
            teams,
            key=TEAM_BOX_KEY,
            label_visibility="collapsed",
            on_change=_set_team,
            width=170,
        )
    if team != ALL_TEAMS:
        _team_view(season, team, now)
        return
    if st.session_state.get(CALENDAR_KEY):
        _calendar(season, day, home, first, last, now)
    _day_view(games, day, season, now, home)
