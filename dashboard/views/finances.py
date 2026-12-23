"""Finances - what teams spend, against the league's salary cap, luxury tax
and apron lines.

The Contracts tab lists every deal on the picked team's books today, season by
season, and the Glossary tab explains the terms. The first tab
reads top to bottom as three questions: where does the picked team sit and
why (its biggest contracts, then the franchise's whole history), how did the
league spend that season, and what do the lines mean (collapsed, for readers
who want it). Every number
has a sentence next to it (dashboard/lib/payroll.py): the first version of
this page showed bare figures and "Over cap" on nearly every team, with no
word that a soft cap makes that normal.
"""

import html

import pandas as pd
import streamlit as st

from core import teams
from core.fmt import money, ordinal
from dashboard.lib import contracts as books
from dashboard.lib import franchises, glossary, payroll, viz
from dashboard.lib import theme as T
from dashboard.lib.data import finances
from dashboard.lib.state import SEASON_KEY
from dashboard.lib.tabs import keyed_tabs

TABS = ["Team payroll", "Contracts", "Glossary"]
TAB_KEY = "finances_tab"
# Who owns which pick changes with every trade, and the sites that keep the
# full list don't allow republishing it, so the page links to them instead.
PICK_TRACKERS = (
    ("RealGM", "https://basketball.realgm.com/nba/draft/future_drafts/detailed"),
    ("Spotrac", "https://www.spotrac.com/nba/draft/future"),
)

EARLY_ERA_CUTOFF = "1996-97"  # Basketball-Reference's own salary data before this era is
# acknowledged by them to be partly extrapolated/minimum-filled

# mart_team_finances.payroll_incomplete_reason values that really do mean
# "Basketball-Reference is missing rows", as opposed to "the number is real
# but low". Saying the wrong one of those about a specific team-season is a
# published factual claim about that team's history, so the two get
# different sentences - see the column's docs in _marts_models.yml.
_SOURCE_GAP_REASONS = ("no_source_data", "sparse_source_data")


def _render_incomplete_caption(team_df) -> None:
    """Explain this team's payroll_likely_incomplete seasons, per reason.

    The single sentence this used to print claimed the source was missing
    most of the roster for every flagged season. That is true for the
    source-gap reasons and false for 'below_half_cap', whose only occurrence
    in the whole mart is 1988-89 Miami - 13 real players, 47% of that year's
    cap, an inaugural expansion roster that was genuinely that cheap. The
    page was publishing a wrong claim about a real NBA season.
    """
    flagged = team_df[team_df["payroll_likely_incomplete"]]
    if flagged.empty:
        return

    # A warehouse published before payroll_incomplete_reason existed (the
    # deployed app reads whatever the last release published) has the flag
    # but not the reason. Rather than guess - guessing is what the bug was -
    # those rows get the third sentence below, which claims only what the
    # flag itself claims.
    if "payroll_incomplete_reason" in flagged:
        reason = flagged["payroll_incomplete_reason"]
    else:
        reason = pd.Series(None, index=flagged.index, dtype=object)

    source_gap = flagged.loc[reason.isin(_SOURCE_GAP_REASONS), "season"].tolist()
    low_only = flagged.loc[reason == "below_half_cap", "season"].tolist()
    unattributed = flagged.loc[
        ~reason.isin((*_SOURCE_GAP_REASONS, "below_half_cap")), "season"
    ].tolist()

    if source_gap:
        st.caption(
            f"No reliable payroll total exists for {', '.join(source_gap)} - "
            "Basketball-Reference's own salary records for that season are missing "
            "most of the roster, not just this team. Shown as a gap in the chart "
            "below rather than a low number."
        )
    if low_only:
        st.caption(
            f"Payroll data for {', '.join(low_only)} is unusually low relative to "
            "that season's cap and may not reflect the full picture, so it is shown "
            "as a gap in the chart below rather than a low number."
        )
    if unattributed:
        st.caption(
            f"Payroll data for {', '.join(unattributed)} may not reflect the full "
            "picture, so it is shown as a gap in the chart below rather than a "
            "low number."
        )


def _prose(text: str) -> str:
    """Escape dollar signs for st.markdown, which reads a pair of them as a
    LaTeX formula: "$190.2M ... That's $2.3M" rendered the words between as
    math until this."""
    return text.replace("$", "\\$")


def _contracts_card(contracts: pd.DataFrame) -> str:
    rows = [
        f'<div class="bip-row">{T.rank_badge(int(r.salary_rank))}'  # type: ignore[arg-type]  # stubs type an itertuples field as any scalar
        f'<span class="bip-name">{html.escape(str(r.player))}</span>'
        f'<span class="bip-team">{r.share_of_payroll:.0%}</span>'
        f'<span class="bip-val">{money(r.salary_usd)}</span></div>'  # type: ignore[arg-type]  # stubs type an itertuples field as any scalar
        for r in contracts.head(5).itertuples()
    ]
    return f'<div class="bip-card"><h4>Biggest contracts</h4>{"".join(rows)}</div>'


def _all_salaries(contracts: pd.DataFrame, season: str) -> None:
    """Everyone the team paid that season, behind the top five."""
    if len(contracts) <= 5:
        return
    with st.expander(f"All {len(contracts)} salaries in {season}"):
        st.dataframe(
            pd.DataFrame(
                {
                    "Player": contracts["player"],
                    "Salary": contracts["salary_usd"].astype("float64"),
                    "% of payroll": contracts["share_of_payroll"] * 100,
                }
            ),
            hide_index=True,
            width="stretch",
            column_config={
                "Salary": st.column_config.NumberColumn(format="$%,.0f"),
                "% of payroll": st.column_config.NumberColumn(format="%.1f%%"),
            },
        )


def _render_team_season(
    team_df: pd.DataFrame, league: pd.DataFrame, team_name: str, season: str
) -> None:
    row_df = team_df[team_df["season"] == season]
    if row_df.empty:
        st.info(f"No payroll data for the {team_name} in {season}.")
        return
    row = row_df.iloc[0]
    contracts = (
        finances.team_contracts(season, row["team_abbreviation"])
        if finances.team_contracts_available()
        else None
    )
    rank = payroll.league_rank(league, row["team_abbreviation"])
    st.markdown(_prose(payroll.team_summary(row, row["era_name"], rank, contracts)))

    label, color = payroll.bracket(row)
    reliable = label != "Data incomplete"
    k1, k2, k3 = st.columns(3)
    k1.markdown(
        T.kpi("Payroll", money(row["team_payroll"]) if reliable else "N/A"),
        unsafe_allow_html=True,
    )
    k2.markdown(
        T.kpi("League rank", f"{ordinal(rank[0])} of {rank[1]}" if rank else "N/A"),
        unsafe_allow_html=True,
    )
    k3.markdown(T.kpi("Status", label, accent=color), unsafe_allow_html=True)
    if contracts is not None and len(contracts) and reliable:
        st.markdown(_contracts_card(contracts), unsafe_allow_html=True)
        _all_salaries(contracts, season)


def _page_header(all_seasons: pd.DataFrame, cap_df: pd.DataFrame) -> str:
    """Title, freshness line and a note when the picked season has no salary
    data; returns the season the page shows."""
    # The sidebar's season, like every other page - a second season picker
    # here would disagree with it. Payroll starts in 1984-85 while games go
    # back to 1979-80, so an earlier pick falls back to the latest season.
    latest = all_seasons["season"].max()
    picked = st.session_state.get(SEASON_KEY) or latest
    season = picked if picked in set(all_seasons["season"]) else latest

    st.markdown(f"## Finances &nbsp;{T.chip(season)}", unsafe_allow_html=True)
    fetched = (
        all_seasons["payroll_fetched_at_utc"].max()
        if "payroll_fetched_at_utc" in all_seasons
        else None
    )
    st.caption(payroll.freshness_text(fetched, latest, cap_df["season"].max()))
    if season != picked:
        st.caption(
            f"No salary data for {picked} (it starts in "
            f"{all_seasons['season'].min()}), so this shows {season}."
        )
    return season


def _league_section(league: pd.DataFrame, team_df: pd.DataFrame, season: str) -> None:
    """The league that season: summary, payroll snapshot, how to read it."""
    st.markdown(f"### The league in {season}")
    st.markdown(_prose(payroll.league_summary(league, season)))
    snapshot = payroll.reliable(league).copy()
    snapshot["team_name"] = snapshot["era_name"]
    snapshot["bar_color"] = [payroll.bracket(r)[1] for _, r in snapshot.iterrows()]
    this_season = team_df[team_df["season"] == season]
    highlight = this_season["era_name"].iloc[0] if len(this_season) else None
    # A snapshot of a few surviving teams compares nothing (1986-87 has one
    # usable payroll out of 23), so below half the league it says so instead.
    if len(snapshot) * 2 < len(league):
        st.info(
            f"Too few teams have reliable salary data in {season} to compare "
            "them - Basketball-Reference's records for that season are "
            "missing most rosters."
        )
    else:
        st.plotly_chart(
            viz.league_payroll_snapshot(snapshot, highlight=highlight),
            width="stretch",
            config=viz.PLOTLY_CONFIG,
        )

    with st.expander("How to read this", expanded=False):
        st.markdown(_prose(payroll.HOW_TO_READ))


def _payroll_table(team_df: pd.DataFrame) -> None:
    display_df = team_df[
        [
            "season",
            "era_name",
            "team_payroll",
            "salary_cap",
            "luxury_tax",
            "first_apron",
            "second_apron",
            "payroll_pct_of_cap",
        ]
    ].copy()
    # Stored as a ratio (1.23 = 123% of cap); NumberColumn's printf format
    # doesn't scale for us.
    display_df["payroll_pct_of_cap"] = display_df["payroll_pct_of_cap"] * 100
    display_df["status"] = [payroll.bracket(r)[0] for _, r in team_df.iterrows()]
    display_df = display_df.rename(
        columns={
            "season": "Season",
            "era_name": "Team",
            "team_payroll": "Payroll",
            "salary_cap": "Salary cap",
            "luxury_tax": "Luxury tax",
            "first_apron": "1st apron",
            "second_apron": "2nd apron",
            "payroll_pct_of_cap": "% of cap",
            "status": "Status",
        }
    )
    money_col = st.column_config.NumberColumn(format="$%,.0f")
    with st.expander("Show full season-by-season table"):
        st.dataframe(
            display_df,
            hide_index=True,
            width="stretch",
            column_config={
                "Payroll": money_col,
                "Salary cap": money_col,
                "Luxury tax": money_col,
                "1st apron": money_col,
                "2nd apron": money_col,
                "% of cap": st.column_config.NumberColumn(format="%.0f%%"),
            },
        )


def _team_section(
    team: str,
    team_name: str,
    team_df: pd.DataFrame,
    league: pd.DataFrame,
    cap_df: pd.DataFrame,
    season: str,
) -> None:
    """One franchise: this season's position, then its whole history."""
    st.markdown(f"### {team_name}")
    note = franchises.FRANCHISE_NOTES.get(team)
    if note:
        st.caption(note)
    _render_team_season(team_df, league, team_name, season)

    st.markdown("#### Payroll history")
    if (team_df["season"] < EARLY_ERA_CUTOFF).any():
        st.caption(
            "Seasons before 1996-97 use payroll figures Basketball-Reference "
            "itself notes are partly reconstructed for players with missing "
            "records - treat early-era numbers as directionally right, not exact."
        )
    st.plotly_chart(
        viz.team_finances_trend(team_df, cap_df, eras=franchises.era_spans(team_df)),
        width="stretch",
        config=viz.PLOTLY_CONFIG,
    )
    _render_incomplete_caption(team_df)
    _payroll_table(team_df)


def _contracts_tab(team_df: pd.DataFrame, team_name: str) -> None:
    """Every contract on the team's books today, season by season."""
    st.markdown(f"### {team_name}")
    code = str(team_df.sort_values("season")["team_abbreviation"].iloc[-1])
    rows = (
        finances.future_contracts(code) if finances.future_contracts_available() else pd.DataFrame()
    )
    if rows.empty:
        st.info("Future contracts arrive with the next data refresh.")
        return
    st.markdown(_prose(books.summary(rows, team_name)))
    st.markdown(books.table_html(rows), unsafe_allow_html=True)
    updated = pd.Timestamp(rows["fetched_at_utc"].max())
    st.caption(
        "PO = player option, TO = team option. "
        f"Updated {updated:%b} {updated.day}, {updated.year}. {books.METHOD_NOTE}"
    )
    links = " or ".join(f"[{name}]({url})" for name, url in PICK_TRACKERS)
    st.markdown(f"**Draft picks:** for who owns which future pick, see {links}.")


def _glossary_tab() -> None:
    st.markdown("### How the money works")
    st.markdown("#### The league's lines")
    st.markdown(_prose(payroll.HOW_TO_READ))
    for heading, entries in glossary.FINANCES:
        st.markdown(f"#### {heading}")
        st.markdown("\n".join(f"- **{term}:** {_prose(text)}" for term, text in entries))
    links = " or ".join(f"[{name}]({url})" for name, url in PICK_TRACKERS)
    st.markdown(f"Who owns which pick changes with every trade. For the current list, see {links}.")


def render() -> None:
    if not finances.team_finances_available():
        st.markdown("## Finances", unsafe_allow_html=True)
        st.info("Payroll data hasn't been loaded into this warehouse yet.")
        return

    all_seasons = finances.team_payroll_history()
    if all_seasons.empty:
        st.markdown("## Finances", unsafe_allow_html=True)
        st.info("No payroll data available.")
        return
    all_seasons = franchises.annotate(all_seasons)
    cap_df = finances.salary_cap_history()

    season = _page_header(all_seasons, cap_df)

    franchise_ids = sorted(all_seasons["franchise"].unique(), key=teams.franchise_name)
    team = st.selectbox(
        "Team",
        franchise_ids,
        index=franchise_ids.index("BOS") if "BOS" in franchise_ids else 0,
        format_func=teams.franchise_name,
    )
    team_df = all_seasons[all_seasons["franchise"] == team].sort_values("season")
    league = all_seasons[all_seasons["season"] == season]

    active, tabs = keyed_tabs(TABS, TAB_KEY)
    with tabs[active]:
        if active == "Contracts":
            _contracts_tab(team_df, teams.franchise_name(team))
        elif active == "Glossary":
            _glossary_tab()
        else:
            # The team a reader picked comes first; the league follows it.
            _team_section(team, teams.franchise_name(team), team_df, league, cap_df, season)
            _league_section(league, team_df, season)
            st.caption(payroll.METHOD_NOTE)
