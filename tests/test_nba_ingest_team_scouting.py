"""The team play-type and team shot-location pulls in ingestion/nba_ingest.py,
with the API replaced: what each call asks for, how answers are shaped, and
which seasons ask for them."""

import pandas as pd

from core.constants import SCOUTING_FIRST_SEASON
from ingestion import nba_ingest as ni


def test_scouting_gate_starts_at_the_first_scouting_season():
    assert SCOUTING_FIRST_SEASON == "2024-25"
    assert not ni.has_team_scouting("2023-24")
    assert ni.has_team_scouting("2024-25")
    assert ni.has_team_scouting("2026-27")


def test_team_play_types_leave_out_putbacks_and_misc():
    assert "OffRebound" not in ni.TEAM_PLAY_TYPES
    assert "Misc" not in ni.TEAM_PLAY_TYPES
    assert len(ni.TEAM_PLAY_TYPES) == 9


def _team_rows(play_type: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "TEAM_ID": [1, 2],
            "TEAM_ABBREVIATION": ["AAA", "BBB"],
            "PLAY_TYPE": [play_type] * 2,
            "POSS_PCT": [0.1, 0.2],
            "PPP": [1.0, 1.1],
            "POSS": [100, 200],
        }
    )


def test_fetch_team_play_types_asks_both_sides_for_every_play_type(monkeypatch):
    asked = []

    def fake(cls, **kw):
        asked.append(kw)
        return _team_rows(kw["play_type_nullable"])

    monkeypatch.setattr(ni, "call_endpoint", fake)
    df = ni.fetch_team_play_types("2025-26")

    assert len(asked) == 2 * len(ni.TEAM_PLAY_TYPES)
    for kw in asked:
        assert kw["player_or_team_abbreviation"] == "T"
        assert kw["per_mode_simple"] == "Totals"
        assert kw["season"] == "2025-26"
        assert kw["season_type_all_star"] == "Regular Season"
    groupings = [kw["type_grouping_nullable"] for kw in asked]
    assert groupings.count("offensive") == groupings.count("defensive") == 9
    assert set(df["SIDE"]) == {"offense", "defense"}
    assert len(df) == 2 * 2 * len(ni.TEAM_PLAY_TYPES)
    assert set(df["season"]) == {"2025-26"}


def test_fetch_team_play_types_skips_an_empty_answer(monkeypatch):
    def fake(cls, **kw):
        if kw["play_type_nullable"] == "Cut" and kw["type_grouping_nullable"] == "defensive":
            return pd.DataFrame(columns=_team_rows("Cut").columns)
        return _team_rows(kw["play_type_nullable"])

    monkeypatch.setattr(ni, "call_endpoint", fake)
    df = ni.fetch_team_play_types("2025-26")
    assert len(df) == 2 * (2 * len(ni.TEAM_PLAY_TYPES) - 1)


def _zone_answer(stat_prefix: str) -> pd.DataFrame:
    columns = pd.MultiIndex.from_tuples(
        [
            ("", "TEAM_ID"),
            ("", "TEAM_NAME"),
            ("Restricted Area", f"{stat_prefix}FGM"),
            ("Restricted Area", f"{stat_prefix}FGA"),
            ("Mid-Range", f"{stat_prefix}FGM"),
            ("Mid-Range", f"{stat_prefix}FGA"),
        ]
    )
    return pd.DataFrame([[1, "Team A", 300, 450, 80, 200]], columns=columns)


def test_fetch_team_shot_locations_flattens_both_measures_to_the_same_columns(monkeypatch):
    asked = []

    def fake(cls, **kw):
        asked.append(kw)
        return _zone_answer("OPP_" if kw["measure_type_simple"] == "Opponent" else "")

    monkeypatch.setattr(ni, "call_endpoint", fake)
    df = ni.fetch_team_shot_locations("2025-26")

    assert [kw["measure_type_simple"] for kw in asked] == ["Base", "Opponent"]
    for kw in asked:
        assert kw["distance_range"] == "By Zone"
        assert kw["per_mode_detailed"] == "Totals"
    assert {"TEAM_ID", "RESTRICTED_AREA_FGA", "RESTRICTED_AREA_FGM", "MID_RANGE_FGA"} <= set(
        df.columns
    )
    assert not any(c.startswith("RESTRICTED_AREA_OPP") for c in df.columns)
    assert list(df["SIDE"]) == ["offense", "defense"]
    assert set(df["season"]) == {"2025-26"}


def test_new_datasets_are_shrink_guarded():
    assert {"team_play_types", "team_shot_locations"} <= ni.SHRINK_GUARDED
