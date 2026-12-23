"""Ingest every contract each team has on its books, future seasons included,
from Basketball-Reference.

For each current team, fetches https://www.basketball-reference.com/contracts/
{BBREF_CODE}.html and reads its "Payroll Table" (id="contracts"): one row per
player, a salary for each of the next six seasons, coloured when that season
is a player or a team option, and what is left that is guaranteed. Writes

    data/raw/team_future_contracts/{season}.parquet - one row per player per
        contract season: snapshot_season, team_abbreviation, bbref_player_id,
        player, contract_season, salary_usd, option_type ('player', 'team' or
        null), guaranteed_usd (the player's total left, repeated on each of
        his rows), fetched_at_utc

The page only shows contracts as they stand today, so a season's file is
replaced on every run and keeps the last look at that season's books.
Players listed with no salary at all (two-way deals, mostly) are left out.

Fetching, the 3.5 second throttle, retries and backing off when told to are
team_payroll_ingest's. Nothing is written unless every team was fetched and
the result isn't suspiciously smaller than the file it replaces: this is one
snapshot of the league, and half of it would read as teams with no contracts.

Usage:
    python ingestion/team_contracts_ingest.py --season 2026-27 --teams ATL BOS ...
"""

from __future__ import annotations

import argparse
import html as html_lib
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

# Run as `python ingestion/team_contracts_ingest.py`, so the repo root is not on the path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import paths
from core.io import (
    TransientError,
    atomic_write_parquet,
    parquet_row_count,
    retry_transient,
    suspicious_shrink,
)
from ingestion import team_payroll_ingest as payroll

OUT_DIR = paths.raw_dir() / "team_future_contracts"
COLUMNS = [
    "snapshot_season",
    "team_abbreviation",
    "bbref_player_id",
    "player",
    "contract_season",
    "salary_usd",
    "option_type",
    "guaranteed_usd",
    "fetched_at_utc",
]
OPTIONS = {"salary-pl": "player", "salary-tm": "team"}

log = logging.getLogger("team_contracts_ingest")

_SEASON_RE = re.compile(r'<th[^>]*aria-label="(\d{4}-\d{2})"[^>]*data-stat="(y\d)"')
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_PLAYER_RE = re.compile(r"/players/[a-z]/([a-z0-9]+)\.html[\"'][^>]*>([^<]+)</a>")
_CELL_RE = re.compile(r"<td([^>]*)>")


def _attribute(attributes: str, name: str) -> str:
    found = re.search(rf'{name}="([^"]*)"', attributes)
    return found.group(1) if found else ""


def parse_contracts(html: str) -> list[dict]:
    """One dict per player per season with a salary, from a team's contracts page."""
    parts = html.split('id="contracts"', 1)
    if len(parts) < 2:
        return []
    table = parts[1].split("</table>", 1)[0]
    seasons = {stat: season for season, stat in _SEASON_RE.findall(table)}
    body = table.split("<tbody>", 1)[-1].split("</tbody>", 1)[0]
    out: list[dict] = []
    for row in _ROW_RE.findall(body):
        who = _PLAYER_RE.search(row)
        if who is None:
            continue
        cells = {_attribute(a, "data-stat"): a for a in _CELL_RE.findall(row)}
        guaranteed = _attribute(cells.get("remain_gtd", ""), "csk")
        for stat, season in seasons.items():
            attributes = cells.get(stat, "")
            salary = _attribute(attributes, "csk")
            if not salary.isdigit():
                continue
            classes = _attribute(attributes, "class").split()
            out.append(
                {
                    "bbref_player_id": who.group(1),
                    "player": html_lib.unescape(who.group(2)),
                    "contract_season": season,
                    "salary_usd": int(salary),
                    "option_type": next((OPTIONS[c] for c in classes if c in OPTIONS), None),
                    "guaranteed_usd": int(guaranteed) if guaranteed.isdigit() else None,
                }
            )
    return out


def fetch_contracts_html(team_code: str) -> str | None:
    """A team's contracts page, or None for a 404; retried as payroll pages are."""
    url = f"https://www.basketball-reference.com/contracts/{team_code}.html"
    return retry_transient(
        lambda: payroll._get_page(url),
        attempts=payroll.MAX_RETRIES,
        transient=payroll.TRANSIENT_ERRORS,
        delay=payroll._retry_delay,
        label=url,
        log=log,
        max_retry_after=payroll.MAX_RETRY_AFTER_SECONDS,
    )


def write_snapshot(season: str, team_codes: list[str], allow_shrink: bool = False) -> bool:
    """Fetch every team and replace the season's file. False, with the old
    file kept, when a team failed or came back empty."""
    records: list[dict] = []
    for code in team_codes:
        try:
            html = fetch_contracts_html(payroll.bbref_code(code, season))
        except (requests.RequestException, TransientError) as exc:
            log.error("Could not fetch %s: %s - nothing written", code, exc)
            return False
        rows = parse_contracts(html or "")
        if not rows:
            log.error("No contracts read for %s - nothing written (has the page changed?)", code)
            return False
        fetched_at = datetime.now(UTC).replace(tzinfo=None)
        records += [
            {
                "snapshot_season": season,
                "team_abbreviation": code,
                **row,
                "fetched_at_utc": fetched_at,
            }
            for row in rows
        ]
    df = pd.DataFrame.from_records(records, columns=COLUMNS)
    df["salary_usd"] = df["salary_usd"].astype("int64")
    df["guaranteed_usd"] = df["guaranteed_usd"].astype("Int64")
    df["option_type"] = df["option_type"].astype("string")
    df["fetched_at_utc"] = pd.to_datetime(df["fetched_at_utc"])

    out_path = OUT_DIR / f"{season}.parquet"
    existing = parquet_row_count(out_path)
    if not allow_shrink and suspicious_shrink(len(df), existing):
        log.error("%s: %d rows would replace %d - kept the old file", season, len(df), existing)
        return False
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write_parquet(df, out_path)
    log.info("Wrote %s: %d contract seasons, %d teams", out_path.name, len(df), len(team_codes))
    return True


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", required=True, help="The current season, e.g. 2026-27")
    parser.add_argument("--teams", nargs="+", required=True, help="nba_api team codes")
    parser.add_argument("--allow-shrink", action="store_true")
    args = parser.parse_args()
    if not write_snapshot(args.season, args.teams, allow_shrink=args.allow_shrink):
        sys.exit(1)


if __name__ == "__main__":
    main()
