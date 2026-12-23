"""ingestion/team_contracts_ingest.py: reading a team's contracts page and
replacing the snapshot only with a whole one."""

import pandas as pd
import pytest

from core import paths
from ingestion import team_contracts_ingest as ingest

PAGE = paths.PROJECT_ROOT / "data" / "fixtures" / "bbref_contracts_page.html"


@pytest.fixture
def html():
    return PAGE.read_text(encoding="utf-8")


def test_the_rows_add_up_to_the_pages_own_team_totals(html):
    rows = pd.DataFrame(ingest.parse_contracts(html))
    totals = rows.groupby("contract_season")["salary_usd"].sum().to_dict()
    assert totals == {
        "2026-27": 196_130_556,
        "2027-28": 201_629_313,
        "2028-29": 190_043_004,
        "2029-30": 124_933_839,
        "2030-31": 53_940_000,
        "2031-32": 57_420_000,
    }
    assert rows.drop_duplicates("bbref_player_id")["guaranteed_usd"].sum() == 704_420_980


def test_options_are_read_from_the_cell_colours(html):
    options = {
        (r["player"], r["contract_season"]): r["option_type"] for r in ingest.parse_contracts(html)
    }
    assert options[("Victor Wembanyama", "2031-32")] == "player"
    assert options[("Dylan Harper", "2027-28")] == "team"
    assert options[("De'Aaron Fox", "2027-28")] is None


def test_players_with_no_salary_listed_are_left_out(html):
    assert "Maliq Brown" in html
    assert "Maliq Brown" not in {r["player"] for r in ingest.parse_contracts(html)}


def test_a_page_without_the_table_reads_as_nothing():
    assert ingest.parse_contracts("<html></html>") == []


def _run(monkeypatch, tmp_path, pages, **kwargs):
    monkeypatch.setattr(ingest, "OUT_DIR", tmp_path)
    monkeypatch.setattr(ingest, "fetch_contracts_html", lambda code: pages.get(code))
    return ingest.write_snapshot("2026-27", ["SAS", "BKN"], **kwargs)


def test_a_whole_snapshot_is_written_under_this_projects_codes(monkeypatch, tmp_path, html):
    # Basketball-Reference files the Nets under BRK.
    assert _run(monkeypatch, tmp_path, {"SAS": html, "BRK": html})
    df = pd.read_parquet(tmp_path / "2026-27.parquet")
    assert list(df.columns) == ingest.COLUMNS
    assert set(df["team_abbreviation"]) == {"SAS", "BKN"}


def test_one_unreadable_team_keeps_the_old_snapshot(monkeypatch, tmp_path, html):
    assert _run(monkeypatch, tmp_path, {"SAS": html, "BRK": html})
    before = (tmp_path / "2026-27.parquet").read_bytes()
    assert not _run(monkeypatch, tmp_path, {"SAS": html, "BRK": "<html></html>"})
    assert (tmp_path / "2026-27.parquet").read_bytes() == before
