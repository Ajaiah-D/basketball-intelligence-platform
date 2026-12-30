"""Predict the upcoming slate and append the results.

The predictions table is append-only on purpose. A public track record is
only worth anything if the predictions in it cannot be revised after the
games are played, so a re-run inserts new rows rather than replacing old
ones, and every row carries the model version that produced it.

The warehouse is rebuilt every week, so the table alone could not keep that
promise: data/predictions/history.csv, committed with every refresh, is the
source of truth. Each run appends its predictions to the CSV and to the
table; scripts/load_to_duckdb.py rebuilds the table from the CSV. A game is
predicted again by every run until it is played - ml.evaluate grades the
earliest prediction, the page shows the latest - so a game has one row per
run, and (game_id, model_version, predicted_at) is the key.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from core import paths
from core.io import atomic_write_bytes

# ridge-v1 (to 2026-12-01) was fit and served on Elo alone; ridge-v2 added
# back-to-backs and season and last-10 form (ml/ridge_v2.py, kept as the
# benchmark); lineup-v3 weighs who is likely to play and how much each of
# them is worth on top of a team rating (ml/lineup_model.py). The history
# keeps every version's rows; the track record grades each game on its
# first prediction, whichever version made it, and shows the versions apart.
MODEL_VERSION = "lineup-v3"

# The table's columns, in order, with their DuckDB types. The CSV has
# exactly these columns in this order, and the loader reads it with exactly
# these types, so a rebuilt table matches one ml.predict created.
PREDICTION_COLUMNS: dict[str, str] = {
    "prediction_id": "varchar",
    "model_version": "varchar",
    "predicted_at": "timestamp",
    "game_id": "varchar",
    "season": "varchar",
    "game_date": "date",
    "home_team_id": "bigint",
    "away_team_id": "bigint",
    "predicted_margin": "double",
    "win_probability": "double",
}

CREATE_TABLE = (
    "create table if not exists predictions (\n"
    + ",\n".join(f"    {name:<16} {kind}" for name, kind in PREDICTION_COLUMNS.items())
    + "\n)"
)

# One row per game per run: a run stamps every row with the same
# predicted_at, and later runs predict the same game again on purpose.
HISTORY_KEY = ("game_id", "model_version", "predicted_at")

# Set to 1 by `weekly_refresh.py --no-publish`: a dry run still writes the
# warehouse copy's table, but must not add rows to the committed history
# that the next real run would then commit as if they had been published.
DRY_RUN_ENV = "BIP_DRY_RUN"

# Production forecasting window: the slate the model can plausibly speak to
# right now, not the whole rest of the season.
THROUGH_DAYS_AHEAD = 7

# Fixed width with microseconds always present, so the strings sort in time
# order and the same instant is always written the same way.
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"

log = logging.getLogger(__name__)


def upcoming_slate(con, through: date, as_of: date | None = None) -> pd.DataFrame:
    """Scheduled, not-yet-played REGULAR SEASON games from `as_of` (default:
    no lower limit) up to and including `through`. game_status = 1 alone
    would also include preseason - Task 8 found the schedule feed needs
    is_regular_season to separate them (gameStatus doesn't carry a game-type
    distinction).

    Left out:
    - A game whose teams are not decided yet: the NBA Cup's knockout games
      are in the feed as team 0 vs team 0 until the group stage ends. A pick
      between two unknown teams says nothing, and it would be the first
      prediction the track record grades. The game is predicted once both
      teams are known.
    - A game dated before `as_of`. It was postponed, and is predicted when
      it has its new date, or it has been played and the feed is behind; a
      pick made now would be graded as if it had been made before tip-off.
    - A game that already has a result, whatever the schedule still says.
      A 0-0 final is not one: the game was called off and may be replayed.

    A game listed twice (an old and a new date) counts once, on the later."""
    return con.execute(
        """
        select season, game_id, game_date, home_team_id, away_team_id,
               is_neutral_site
        from main_staging.stg_schedule s
        where game_status = 1 and is_regular_season
          and home_team_id <> 0 and away_team_id <> 0
          and not exists (
              select 1 from main_marts.fct_team_game f
              where f.game_id = s.game_id
                and not (f.home_points = 0 and f.away_points = 0)
          )
        qualify row_number() over (partition by game_id order by game_date desc) = 1
            and game_date <= ? and game_date >= coalesce(?, game_date)
        order by game_date, game_id
        """,
        [through, as_of],
    ).df()


def stamp_predictions(rows: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Give model output its id, model version and time, in table column order.

    `now` is for tests; a real run stamps the current UTC time (naive, as
    the table stores it).
    """
    stamped = rows.copy()
    stamped["prediction_id"] = [str(uuid.uuid4()) for _ in range(len(stamped))]
    stamped["model_version"] = MODEL_VERSION
    stamped["predicted_at"] = now or datetime.now(UTC).replace(tzinfo=None)
    return stamped[list(PREDICTION_COLUMNS)].reset_index(drop=True)


def write_predictions(con, predictions: pd.DataFrame) -> int:
    """Append stamped predictions to the warehouse table. Returns the number
    of rows written."""
    if predictions.empty:
        return 0
    con.execute(CREATE_TABLE)
    columns = ", ".join(PREDICTION_COLUMNS)
    con.register("_incoming", predictions[list(PREDICTION_COLUMNS)])
    try:
        con.execute(f"insert into predictions ({columns}) select {columns} from _incoming")
    finally:
        con.unregister("_incoming")
    return len(predictions)


# -- the committed history ------------------------------------------------------


def _format(value: object, kind: str) -> str:
    # Each value always becomes the same text, so writing a row read back
    # from the CSV reproduces its bytes. Floats use the shortest repr that
    # round-trips: no precision lost, no %.6f rounding of the public record.
    if value is None or pd.isna(value):  # type: ignore[call-overload]
        return ""
    if kind == "timestamp":
        stamp = pd.Timestamp(value)  # type: ignore[arg-type]
        # The table stores naive UTC; an aware value must not be written in
        # its own zone and then read back as if it were UTC.
        if stamp.tzinfo is not None:
            stamp = stamp.tz_convert("UTC").tz_localize(None)
        return stamp.strftime(TIMESTAMP_FORMAT)
    if kind == "date":
        return pd.Timestamp(value).strftime("%Y-%m-%d")  # type: ignore[arg-type]
    if kind == "bigint":
        return str(int(value))  # type: ignore[call-overload]
    if kind == "double":
        return repr(float(value))  # type: ignore[arg-type]
    return str(value)


def _check_header(header: list[str], path: Path) -> None:
    if header != list(PREDICTION_COLUMNS):
        raise ValueError(
            f"{path} has header {header}, expected {list(PREDICTION_COLUMNS)}; "
            "the history is never rewritten, so fix it by hand"
        )


def append_history(predictions: pd.DataFrame, path: Path) -> int:
    """Append stamped predictions to the history CSV. Returns rows added.

    Rows already in the file (same game, model version and predicted_at - a
    retried run) are skipped. The batch is sorted by predicted_at then
    game_id; a batch that would sort before the file's last row is refused,
    because the only way to keep that order would be to reorder past rows.
    Past rows' bytes are copied as they are, in the file's own line ending,
    and the whole file is swapped in atomically: a crash leaves the old
    history, never a half-written row.
    """
    if predictions.empty:
        return 0
    kinds = list(PREDICTION_COLUMNS.values())
    batch = [
        [_format(v, kind) for v, kind in zip(row, kinds, strict=True)]
        for row in predictions[list(PREDICTION_COLUMNS)].itertuples(index=False)
    ]
    names = list(PREDICTION_COLUMNS)
    key_at = [names.index(k) for k in HISTORY_KEY]
    order_at = (names.index("predicted_at"), names.index("game_id"))

    def key(row: list[str]) -> tuple[str, ...]:
        return tuple(row[i] for i in key_at)

    def order(row: list[str]) -> tuple[str, ...]:
        return tuple(row[i] for i in order_at)

    if len({key(r) for r in batch}) != len(batch):
        raise ValueError("the batch holds a duplicate (game_id, model_version, predicted_at)")
    batch.sort(key=order)

    existing = path.read_bytes() if path.exists() else b""
    newline = "\n"
    seen: set[tuple[str, ...]] = set()
    last: tuple[str, ...] | None = None
    if existing:
        text = existing.decode("utf-8")
        if not text.endswith("\n"):
            raise ValueError(f"{path} does not end with a newline")
        if text.split("\n", 1)[0].endswith("\r"):
            newline = "\r\n"
        rows = list(csv.reader(io.StringIO(text, newline="")))
        _check_header(rows[0], path)
        seen = {key(r) for r in rows[1:]}
        last = max((order(r) for r in rows[1:]), default=None)

    new = [r for r in batch if key(r) not in seen]
    if not new:
        return 0
    if last is not None and order(new[0]) < last:
        raise ValueError(
            f"predictions stamped {new[0][order_at[0]]} are older than the newest "
            f"row in {path} ({last[0]}); appending them would break its order. "
            "Check the system clock (predicted_at is UTC now), or if that last "
            "row's time is wrong, fix it by hand and commit the fix"
        )

    out = io.StringIO()
    writer = csv.writer(out, lineterminator=newline)
    if not existing:
        writer.writerow(names)
    writer.writerows(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(existing + out.getvalue().encode("utf-8"), path)
    return len(new)


def read_history_sql() -> str:
    """A select over the history CSV (the one ? parameter is its path) that
    yields the table's columns with the table's types."""
    columns = ", ".join(f"'{name}': '{kind.upper()}'" for name, kind in PREDICTION_COLUMNS.items())
    return (
        "select * from read_csv(?, header = true, auto_detect = false, "
        f"delim = ',', quote = '\"', columns = {{{columns}}})"
    )


def load_history(con, path: Path) -> int:
    """Replace main.predictions with the history CSV's rows. Returns the row
    count. Runs inside the caller's transaction, if it has one."""
    with path.open(encoding="utf-8", newline="") as f:
        _check_header(next(csv.reader(f), []), path)
    con.execute(f"create or replace table main.predictions as {read_history_sql()}", [str(path)])
    row = con.execute("select count(*) from main.predictions").fetchone()
    return int(row[0]) if row else 0


# -- the run --------------------------------------------------------------------


def fit_and_predict(con, through: date | None = None, as_of: date | None = None) -> pd.DataFrame:
    """Fit on every result in the warehouse and predict the slate from
    `as_of` (default: today) through `through` (default: THROUGH_DAYS_AHEAD
    from `as_of`). Returns stamped rows in table column order; empty when
    nothing is scheduled. Raises ValueError when the warehouse can't support
    the model (ml.lineup_model.check_history), rather than publish a guess."""
    from ml.lineup_model import predict_slate

    as_of = as_of or date.today()
    through = through or as_of + timedelta(days=THROUGH_DAYS_AHEAD)
    slate = upcoming_slate(con, through, as_of)
    if slate.empty:
        return pd.DataFrame(columns=list(PREDICTION_COLUMNS))
    return stamp_predictions(predict_slate(con, slate, as_of))


def is_dry_run() -> bool:
    """Whether DRY_RUN_ENV asks this run to leave the history alone."""
    return os.environ.get(DRY_RUN_ENV, "") not in ("", "0")


def main() -> None:
    """Predict the coming week, append it to the history CSV (unless this is
    a dry run) and to the warehouse table."""
    import duckdb

    through = date.today() + timedelta(days=THROUGH_DAYS_AHEAD)
    con = duckdb.connect(str(paths.warehouse_path()))
    try:
        predictions = fit_and_predict(con, through)
        if predictions.empty:
            log.info("No games scheduled through %s; wrote 0 predictions.", through)
            return
        # The CSV first: if the table insert then fails, the next load
        # rebuilds the table from the CSV. The other way round, a published
        # prediction could be missing from the record it is graded from.
        history = paths.predictions_history_path()
        if is_dry_run():
            log.info("Dry run (%s set): not appending to %s", DRY_RUN_ENV, history)
        else:
            try:
                added = append_history(predictions, history)
            except ValueError as exc:
                # The last line of the step's output is what the refresh
                # records as the failure, so make it the reason, not a
                # traceback's tail.
                log.error("Not writing predictions: %s", exc)
                raise SystemExit(1) from exc
            log.info("Appended %d predictions to %s", added, history)
        written = write_predictions(con, predictions)
        log.info("Wrote %d predictions for games through %s.", written, through)
    finally:
        con.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    main()
