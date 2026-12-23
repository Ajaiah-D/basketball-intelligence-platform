"""A team's books, season by season: the grid the Finances page's Contracts tab
draws and the sentences beside it. Pure functions over
mart_team_future_contracts rows, no Streamlit."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd

from core.fmt import money

# Written beside the number, so an option never depends on colour alone.
OPTION_MARKS = {
    "player": ("PO", "Player option: his choice whether to play this season on this deal."),
    "team": ("TO", "Team option: the team's choice whether to keep him this season."),
}


def books(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per player, biggest current salary first (then the biggest
    later one, for a deal that starts next season), a column per season."""
    wide = rows.pivot_table(
        index=["bbref_player_id", "player"], columns="contract_season", values="salary_usd"
    ).sort_index(axis=1)
    return wide.sort_values(list(wide.columns), ascending=False, na_position="last")


def totals(rows: pd.DataFrame) -> pd.Series:
    """What the team owes in each season, options included."""
    return rows.groupby("contract_season")["salary_usd"].sum().sort_index()


def guaranteed_left(rows: pd.DataFrame) -> int:
    """The guaranteed money left on every deal: once per player, since each of
    his rows repeats it."""
    return int(rows.drop_duplicates("bbref_player_id")["guaranteed_usd"].fillna(0).sum())


def summary(rows: pd.DataFrame, team_name: str) -> str:
    owed = totals(rows)
    now = owed.index[0]
    text = (
        f"The {team_name} have {rows['bbref_player_id'].nunique()} players on the books, with "
        f"{money(owed.iloc[0])} owed for {now}"
    )
    if len(owed) > 1:
        nxt = owed.index[1]
        later = rows[rows["contract_season"] == nxt]
        optional = later.loc[later["option_type"].notna(), "salary_usd"].sum()
        text += f" and {money(owed.iloc[1])} for {nxt}"
        if optional:
            text += f", {money(optional)} of it in option years"
    return text + "."


def table_html(rows: pd.DataFrame) -> str:
    """The books as a table: players down, seasons across, options marked, and
    the season totals at the foot."""
    wide = books(rows)
    options: dict[tuple[str, str], str] = {
        (str(r.bbref_player_id), str(r.contract_season)): str(r.option_type)
        for r in rows[rows["option_type"].notna()].itertuples()
    }
    guaranteed = rows.drop_duplicates("bbref_player_id").set_index("bbref_player_id")[
        "guaranteed_usd"
    ]
    head = "".join(f"<th>{season}</th>" for season in wide.columns)
    lines = []
    key: Any  # iterrows() index: pandas-stubs types it as a bare Hashable
    for key, salaries in wide.iterrows():
        player_id, player = key
        cells = []
        for season, salary in salaries.items():
            if pd.isna(salary):
                cells.append('<td class="bip-off"></td>')
                continue
            option = options.get((str(player_id), str(season)))
            mark = ""
            if option:
                short, meaning = OPTION_MARKS[option]
                mark = f'<abbr class="bip-opt" title="{html.escape(meaning)}">{short}</abbr>'
            cells.append(f"<td>{mark}{money(salary)}</td>")
        left = guaranteed[player_id]
        cells.append(f"<td>{money(left) if pd.notna(left) else '-'}</td>")
        lines.append(f'<tr><td class="lft tm">{html.escape(player)}</td>{"".join(cells)}</tr>')
    foot = "".join(f"<td>{money(v)}</td>" for v in totals(rows).reindex(wide.columns))
    return (
        '<div class="bip-books"><table class="bip-table">'
        f'<thead><tr><th class="lft">Player</th>{head}<th>Guaranteed left</th></tr></thead>'
        f"<tbody>{''.join(lines)}"
        f'<tr class="bip-total"><td class="lft tm">Total</td>{foot}'
        f"<td>{money(guaranteed_left(rows))}</td></tr></tbody></table></div>"
    )


METHOD_NOTE = (
    "Contracts as Basketball-Reference lists them today, whichever season is picked above. "
    "Totals include option years, some of which may already have been picked up: the source "
    "marks them the same way. Two-way deals and other contracts "
    "with no salary listed are left out."
)
