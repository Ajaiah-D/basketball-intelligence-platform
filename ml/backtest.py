"""The served model against the one it replaced, on the same past games.

Every game is predicted from the results before its date, with weights
fitted on earlier seasons. Takes about a minute and writes nothing.

Run:
    python -m ml.backtest [start season, default 2005-06]
"""

from __future__ import annotations

import logging
import sys

import pandas as pd

from core import paths
from ml import lineup_model, ridge_v2
from ml.lineup_config import FIRST_PREDICTED_SEASON
from ml.train import evaluate

log = logging.getLogger(__name__)


def compare(con, start_season: str = FIRST_PREDICTED_SEASON) -> pd.DataFrame:
    """ml.train.evaluate's numbers for both models, by season and overall,
    on the games both predicted."""
    results = {
        "lineup-v3": lineup_model.backtest(con, start_season),
        "ridge-v2": ridge_v2.backtest(con, start_season),
    }
    both = set.intersection(*(set(r["game_id"]) for r in results.values()))
    rows = []
    for name, result in results.items():
        shared = result[result["game_id"].isin(both)]
        for season, games in [*shared.groupby("season"), ("all", shared)]:
            rows.append({"season": season, "model": name, **evaluate(games)})
    return pd.DataFrame(rows).pivot(index="season", columns="model")


def main() -> None:
    import duckdb

    start = sys.argv[1] if len(sys.argv) > 1 else FIRST_PREDICTED_SEASON
    con = duckdb.connect(str(paths.warehouse_path()), read_only=True)
    try:
        scores = compare(con, start)
    finally:
        con.close()
    log.info("\n%s", scores.round(4).to_string())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    main()
