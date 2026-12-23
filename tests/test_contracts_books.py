"""dashboard/lib/contracts.py and the Finances page's Contracts and Glossary tabs."""

import duckdb
import pandas as pd
from streamlit.testing.v1 import AppTest

from dashboard.lib import contracts, glossary
from dashboard.views import finances

SCRIPT = "from dashboard.views import finances\nfinances.render()"


def _rows():
    cols = ["bbref_player_id", "player", "contract_season", "salary_usd", "option_type"]
    df = pd.DataFrame(
        [
            ("a01", "Al <Ace>", "2026-27", 40_000_000, None),
            ("a01", "Al <Ace>", "2027-28", 44_000_000, "player"),
            ("b01", "Bo Bench", "2026-27", 2_000_000, None),
            ("c01", "Cy Next", "2027-28", 6_000_000, "team"),
        ],
        columns=cols,
    )
    df["guaranteed_usd"] = df["bbref_player_id"].map(
        {"a01": 40_000_000, "b01": 2_000_000, "c01": 0}
    )
    df["fetched_at_utc"] = pd.Timestamp("2026-12-23 18:00")
    df["snapshot_season"] = "2026-27"
    return df


def test_guaranteed_money_counts_each_player_once():
    assert contracts.guaranteed_left(_rows()) == 42_000_000


def test_summary_says_what_is_owed_and_what_is_undecided():
    text = contracts.summary(_rows(), "Testers")
    assert "3 players" in text
    assert "$42.0M owed for 2026-27 and $50.0M for 2027-28" in text
    assert "$50.0M of it in option years" in text


def test_table_marks_options_in_words_and_escapes_names():
    table = contracts.table_html(_rows())
    assert "Al &lt;Ace&gt;" in table
    assert ">PO</abbr>$44.0M" in table and ">TO</abbr>$6.0M" in table
    # Biggest current salary first; a deal starting next season comes last.
    assert table.index("Al &lt;") < table.index("Bo Bench") < table.index("Cy Next")


def _open(tab: str) -> AppTest:
    at = AppTest.from_string(SCRIPT, default_timeout=60)
    at.session_state[finances.TAB_KEY] = tab
    at.run()
    assert not at.exception, at.exception
    return at


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown).replace("\\$", "$")


def test_contracts_tab_lists_the_picked_teams_books(warehouse_with_finances_mart):
    con = duckdb.connect(str(warehouse_with_finances_mart))
    con.register("books", _rows().assign(team_abbreviation="BOS"))
    con.execute("create table main_marts.mart_team_future_contracts as select * from books")
    con.close()
    text = _text(_open("Contracts"))
    assert "Bo Bench" in text and "3 players on the books" in text


def test_contracts_tab_waits_for_a_warehouse_without_the_mart(warehouse_with_finances_mart):
    at = _open("Contracts")
    assert any("next data refresh" in i.value for i in at.info)


def test_glossary_tab_defines_every_term(warehouse_with_finances_mart):
    text = _text(_open("Glossary"))
    for _heading, entries in glossary.FINANCES:
        for term, _meaning in entries:
            assert f"**{term}:**" in text
    assert "Luxury tax line" in text and "$1.00 per dollar since 2025-26" in text
