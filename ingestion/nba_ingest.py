"""Ingest NBA data from the unofficial stats.nba.com API via nba_api.

Pulls, for a given season:
  - Player-level box score game logs   (one API call)
  - Team-level box score game logs     (one API call)
  - Advanced player and team stats     (one API call each, 1996-97 onward)
  - Base player stats, for fouls drawn (one API call, 2005-06 onward)
  - Play-by-play events                (one API call PER GAME - rate limited)
  - Player index and team dimension    (one API call + static data)
  - Defender tracking, overall and at the rim (one API call each, 2013-14 onward)
  - Hustle stats                       (one API call, 2016-17 onward)
  - Shot locations: field goals by zone (one API call, 1996-97 onward)
  - Play types: possessions by Synergy play type
                                       (one API call PER PLAY TYPE, 2015-16 onward)
  - On/off: team ratings with each player on and off the floor
                                       (one API call PER TEAM, 2007-08 onward)
  - Player bio: position, height, weight, college, country, draft (one API call)
  - Birthdates                         (one API call PER PLAYER, only players
                                        not cached yet, at most 50 a run;
                                        --birthdate-backfill fetches them all)

Raw results are written as parquet files to data/raw/. Load them into
DuckDB with scripts/load_to_duckdb.py.

stats.nba.com is unofficial and throttles aggressive clients, so every
request goes through a rate limiter (min interval between calls) plus
retry with exponential backoff. Do not remove the sleeps. Only transient
failures are retried - see call_endpoint.

Game logs are written one parquet per season (data/raw/player_game_logs/
{season}.parquet), so multi-season backfills are resumable: seasons whose
files already exist (and read as valid parquet) are skipped unless --force
is passed. Every write is atomic, so a killed run never leaves half a file.

Play-by-play accumulates: each run fetches only the played games the season's
file doesn't hold yet (newest first, at most --pbp-games of them) and adds
them. It runs last, and if it fails the rest of the run is already on disk.

Replacing a season file with an empty frame, or one under 80% of its rows,
is refused (the old file stays, the run exits 1): a broken or partial
answer from the API should not quietly erase good data. A smaller drop is
normal - the NBA corrects box scores. --allow-shrink overrides it.

Usage:
    python ingestion/nba_ingest.py                      # current season, up to 120 new games of PBP
    python ingestion/nba_ingest.py --season 2025-26 --pbp-games 50
    python ingestion/nba_ingest.py --backfill 1979-80   # everything from 1979-80 to now
    python ingestion/nba_ingest.py --all-pbp            # every missing game (slow: ~1300 calls)
    python ingestion/nba_ingest.py --backfill 2013-14 --birthdate-backfill --pbp-games 0
                                                        # one-off: defense seasons + every birthdate
    python ingestion/nba_ingest.py --smoke-test         # tiny pull to verify the API works
    python ingestion/nba_ingest.py --force --allow-shrink  # accept a smaller re-fetch
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from nba_api.stats.endpoints import (
    commonallplayers,
    commonplayerinfo,
    leaguedashplayershotlocations,
    leaguedashplayerstats,
    leaguedashptdefend,
    leaguedashteamshotlocations,
    leaguedashteamstats,
    leaguegamelog,
    leaguehustlestatsplayer,
    playbyplayv3,
    playerindex,
    scheduleleaguev2,
    synergyplaytypes,
    teamplayeronoffsummary,
)
from nba_api.stats.static import teams as static_teams

# Run as `python ingestion/nba_ingest.py`, so the repo root is not on the path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import paths
from core.constants import (
    ADVANCED_STATS_FIRST_SEASON,
    BIRTHDATE_FIRST_YEAR,
    BIRTHDATE_MAX_NEW_PER_RUN,
    DEFENSE_TRACKING_FIRST_SEASON,
    FOULS_DRAWN_FIRST_SEASON,
    HUSTLE_FIRST_SEASON,
    ON_OFF_FIRST_SEASON,
    PBP_MAX_NEW_GAMES_PER_RUN,
    PLAY_TYPES_FIRST_SEASON,
    SCOUTING_FIRST_SEASON,
    SHOT_LOCATIONS_FIRST_SEASON,
)
from core.io import (
    TransientError,
    atomic_write_parquet,
    backoff_delay,
    is_transient_status,
    is_valid_parquet,
    parquet_row_count,
    retry_transient,
    suspicious_shrink,
)
from core.seasons import current_season, season_range

RAW_DIR = paths.raw_dir()

# --- Rate limiting -----------------------------------------------------------
# stats.nba.com has no published limits; community experience is that bursts
# get you temporarily blocked. Keep >= 1.5s between requests.
MIN_SECONDS_BETWEEN_REQUESTS = 1.5
REQUEST_TIMEOUT = 60
MAX_RETRIES = 4  # attempts in all: waits of 4s, 8s, 16s (plus jitter) between them
BACKOFF_BASE_SECONDS = 4

# What call_endpoint retries. A timeout is also how stats.nba.com turns away
# a client it dislikes - it stops answering rather than refusing - and that
# usually lifts after a while, so it is worth the wait.
TRANSIENT_ERRORS: tuple[type[BaseException], ...] = (
    requests.ConnectionError,
    requests.Timeout,
    # The connection dropped partway through the body.
    requests.exceptions.ChunkedEncodingError,
    TransientError,
)

# Season files a re-fetch may not replace with an empty frame or with less
# than SHRINK_GUARD_MIN_RATIO of their rows (see core.io). Play-by-play is
# left out: run() merges new games into the file, so it only ever grows.
SHRINK_GUARDED = frozenset(
    {
        "player_game_logs",
        "team_game_logs",
        "player_advanced",
        "team_advanced",
        "schedule",
        "player_defend_overall",
        "player_defend_rim",
        "player_hustle",
        "player_on_off",
        "player_shot_locations",
        "player_play_types",
        "player_base",
        "team_play_types",
        "team_shot_locations",
    }
)

log = logging.getLogger("nba_ingest")
_last_request_at = 0.0


def _throttle() -> None:
    global _last_request_at
    elapsed = time.monotonic() - _last_request_at
    if elapsed < MIN_SECONDS_BETWEEN_REQUESTS:
        time.sleep(MIN_SECONDS_BETWEEN_REQUESTS - elapsed)
    _last_request_at = time.monotonic()


def _request_once(endpoint_cls, kwargs: dict) -> list[pd.DataFrame]:
    """One throttled request, with server errors raised as TransientError.

    nba_api never looks at the HTTP status: whatever comes back is parsed as
    JSON, so a 503 page surfaces as a JSONDecodeError (a ValueError) and a
    JSON error body without the expected result set as a KeyError. It does
    keep the status on the response object, so the endpoint is built without
    requesting and the request is made here, where a parse failure can
    still be traced to its status. Only a 429 or 5xx becomes transient. A
    200 that isn't JSON (a moved endpoint, a bad parameter answered with an
    error page) is not: asking again gets the same page.
    """
    _throttle()
    endpoint = endpoint_cls(timeout=REQUEST_TIMEOUT, get_request=False, **kwargs)
    try:
        endpoint.get_request()
    except (ValueError, KeyError) as exc:
        # nba_api has no public accessor for the status, so this reads the
        # private NBAResponse._status_code (checked against nba_api 1.11.4).
        # If a later version renames it, status is None and the error is
        # treated as not transient: it fails fast rather than retrying.
        status = getattr(getattr(endpoint, "nba_response", None), "_status_code", None)
        if isinstance(status, int) and is_transient_status(status):
            raise TransientError(
                f"HTTP {status} from {endpoint_cls.__name__}", status=status
            ) from exc
        raise
    return endpoint.get_data_frames()


def call_endpoint(endpoint_cls, **kwargs) -> pd.DataFrame:
    """Call an nba_api endpoint with throttling, retrying transient failures.

    Returns the endpoint's first result set as a DataFrame. Timeouts,
    dropped connections, 429s and 5xx answers are retried with exponential
    backoff (nba_api doesn't expose response headers, so a 429's Retry-After
    can't be read here). Anything else raises at once: an empty result is a
    valid answer, and a TypeError, KeyError or unparseable 200 would fail
    the same way every time.
    """
    return call_endpoint_frames(endpoint_cls, **kwargs)[0]


def call_endpoint_frames(endpoint_cls, **kwargs) -> list[pd.DataFrame]:
    """call_endpoint, but every result set the endpoint returns, in order."""
    return retry_transient(
        lambda: _request_once(endpoint_cls, kwargs),
        attempts=MAX_RETRIES,
        transient=TRANSIENT_ERRORS,
        delay=lambda exc, attempt: backoff_delay(BACKOFF_BASE_SECONDS, attempt),
        label=endpoint_cls.__name__,
        log=log,
    )


# --- Extractors ---------------------------------------------------------------


def fetch_player_game_logs(season: str) -> pd.DataFrame:
    log.info("Fetching player game logs for %s ...", season)
    df = call_endpoint(
        leaguegamelog.LeagueGameLog,
        season=season,
        player_or_team_abbreviation="P",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d player-game rows", len(df))
    return df


def fetch_team_game_logs(season: str) -> pd.DataFrame:
    log.info("Fetching team game logs for %s ...", season)
    df = call_endpoint(
        leaguegamelog.LeagueGameLog,
        season=season,
        player_or_team_abbreviation="T",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d team-game rows", len(df))
    return df


def fetch_play_by_play(game_ids: list[str], season: str) -> pd.DataFrame:
    log.info(
        "Fetching play-by-play for %d games (rate limited, ~%.0fs minimum) ...",
        len(game_ids),
        len(game_ids) * MIN_SECONDS_BETWEEN_REQUESTS,
    )
    frames: list[pd.DataFrame] = []
    failed = 0
    empty = 0
    for i, game_id in enumerate(game_ids, 1):
        # One bad game shouldn't sink the other nineteen. Programming errors
        # (a TypeError and the like) still propagate.
        try:
            df = call_endpoint(playbyplayv3.PlayByPlayV3, game_id=game_id)
        except (requests.RequestException, TransientError, ValueError, KeyError) as exc:
            log.error("  giving up on game %s: %s", game_id, exc)
            failed += 1
            continue
        if df.empty:
            # Answered, but with nothing in it. It stays "missing", so it is
            # asked for again every run: a game that is always empty shows up
            # in the summary below rather than going unnoticed.
            log.warning("  game %s returned no rows", game_id)
            empty += 1
            continue
        df["season"] = season
        frames.append(df)
        if i % 10 == 0 or i == len(game_ids):
            log.info("  %d/%d games done", i, len(game_ids))
    if failed or empty:
        log.warning(
            "Play-by-play: %d of %d games failed and %d returned no rows - "
            "they stay missing and are tried again next run",
            failed,
            len(game_ids),
            empty,
        )
    if not frames:
        # Not an error: play-by-play is the optional, flaky part of the run,
        # and the games that failed are still missing, so the next run tries
        # them again. The caller decides what an empty answer means.
        log.warning("No play-by-play could be fetched for any of the %d games", len(game_ids))
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


# One event per (game, action number, action id). actionNumber alone repeats
# within a game - a steal or block shares the number of the turnover or miss
# it belongs to - but adding actionId makes it unique (checked against the
# 2025-26 file: 0 repeats over 9,879 rows).
PBP_KEY = ["gameId", "actionNumber", "actionId"]


def play_by_play_game_ids(team_logs: pd.DataFrame) -> list[str]:
    """The game ids in a team game log, most recent first."""
    return team_logs.sort_values("GAME_DATE", ascending=False)["GAME_ID"].drop_duplicates().tolist()


def accumulate_play_by_play(
    season: str, played_game_ids: list[str], max_new_games: int | None
) -> pd.DataFrame | None:
    """The season's play-by-play file with its missing games added.

    Fetches only the played games the file doesn't hold yet, newest first and
    at most max_new_games of them (all of them when None); games whose fetch
    fails are still missing next run, so they are retried then. Returns the
    existing rows plus the new ones, or None when there is nothing new to
    write. The file only grows, which is why it isn't shrink-guarded.
    """
    path = RAW_DIR / "play_by_play" / f"{season}.parquet"
    # An unreadable file is started afresh rather than trusted.
    existing = pd.read_parquet(path) if is_valid_parquet(path) else None
    if existing is not None and "gameId" not in existing.columns:
        log.warning(
            "%s/%s.parquet has no gameId column - starting it afresh", "play_by_play", season
        )
        existing = None
    stored = set(existing["gameId"]) if existing is not None else set()
    missing = [g for g in played_game_ids if g not in stored]
    if not missing:
        log.info("Play-by-play is up to date for %s (%d games)", season, len(stored))
        return None
    if max_new_games is not None:
        if len(missing) > max_new_games:
            log.info(
                "Play-by-play: %d games missing, fetching the %d most recent this run",
                len(missing),
                max_new_games,
            )
        missing = missing[:max_new_games]
    new = fetch_play_by_play(missing, season)
    if new.empty:
        return None
    combined = new if existing is None else pd.concat([existing, new], ignore_index=True)
    return combined.drop_duplicates(PBP_KEY, keep="first", ignore_index=True)


def has_advanced_stats(season: str) -> bool:
    """Whether the NBA publishes advanced stats for `season`. Earlier
    seasons return zero rows; dbt derives their metrics from the box scores
    instead."""
    return int(season[:4]) >= int(ADVANCED_STATS_FIRST_SEASON[:4])


def fetch_player_advanced(season: str) -> pd.DataFrame:
    """Official advanced player stats: OFF/DEF/NET rating, USG%, TS%, AST%,
    REB%, PACE, PIE. One call per season."""
    log.info("Fetching advanced player stats for %s ...", season)
    df = call_endpoint(
        leaguedashplayerstats.LeagueDashPlayerStats,
        season=season,
        measure_type_detailed_defense="Advanced",
        per_mode_detailed="PerGame",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d advanced player rows", len(df))
    return df


def has_fouls_drawn(season: str) -> bool:
    """Whether the NBA counts fouls drawn (PFD) for `season`. Earlier
    seasons answer with the column, but nearly all zeros."""
    return int(season[:4]) >= int(FOULS_DRAWN_FIRST_SEASON[:4])


def fetch_player_base(season: str) -> pd.DataFrame:
    """Base player stats as season totals (LeagueDashPlayerStats, Base
    measure): the box score plus PFD, the personal fouls he drew, which no
    other pull has. One row per player, a traded player's teams already
    added up. One call per season; player_advanced is the same endpoint
    with the Advanced measure, a separate call."""
    log.info("Fetching base player stats for %s ...", season)
    df = call_endpoint(
        leaguedashplayerstats.LeagueDashPlayerStats,
        season=season,
        measure_type_detailed_defense="Base",
        per_mode_detailed="Totals",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d base player rows", len(df))
    return df


def fetch_team_advanced(season: str) -> pd.DataFrame:
    """Official advanced team stats: ratings, pace, four-factor components."""
    log.info("Fetching advanced team stats for %s ...", season)
    df = call_endpoint(
        leaguedashteamstats.LeagueDashTeamStats,
        season=season,
        measure_type_detailed_defense="Advanced",
        per_mode_detailed="PerGame",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d advanced team rows", len(df))
    return df


def fetch_schedule(season: str) -> pd.DataFrame:
    """The full published schedule including unplayed games.

    LeagueGameLog only returns games that have finished, so predicting a
    future slate needs this instead. The NBA publishes the next season's
    schedule in August, so this returns rows before the season starts.
    """
    df = call_endpoint(
        scheduleleaguev2.ScheduleLeagueV2,
        season=season,
        league_id="00",
    )
    log.info("Fetched %d scheduled games for %s", len(df), season)
    return df


def fetch_players(season: str) -> pd.DataFrame:
    log.info("Fetching player index ...")
    df = call_endpoint(
        commonallplayers.CommonAllPlayers,
        is_only_current_season=0,
        season=season,
    )
    log.info("  %d players", len(df))
    return df


def has_defense_tracking(season: str) -> bool:
    """Whether the NBA publishes defender tracking for `season`."""
    return int(season[:4]) >= int(DEFENSE_TRACKING_FIRST_SEASON[:4])


def has_hustle(season: str) -> bool:
    """Whether the NBA publishes a full season of hustle stats for `season`."""
    return int(season[:4]) >= int(HUSTLE_FIRST_SEASON[:4])


def fetch_player_defend(season: str, category: str) -> pd.DataFrame:
    """Defender tracking for one season, as season totals: how opponents shot
    with him as the closest defender. `category` is "Overall" or
    "Less Than 6Ft" (shots at the rim)."""
    log.info("Fetching defender tracking (%s) for %s ...", category, season)
    df = call_endpoint(
        leaguedashptdefend.LeagueDashPtDefend,
        season=season,
        defense_category=category,
        per_mode_simple="Totals",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d defender rows", len(df))
    return df


def fetch_player_hustle(season: str) -> pd.DataFrame:
    """Hustle stats for one season, as season totals: deflections, contested
    shots, charges drawn, loose balls, box-outs."""
    log.info("Fetching hustle stats for %s ...", season)
    df = call_endpoint(
        leaguehustlestatsplayer.LeagueHustleStatsPlayer,
        season=season,
        per_mode_time="Totals",
        season_type_all_star="Regular Season",
    )
    df["season"] = season
    log.info("  %d hustle rows", len(df))
    return df


def has_shot_locations(season: str) -> bool:
    """Whether the NBA publishes shot locations by zone for `season`."""
    return int(season[:4]) >= int(SHOT_LOCATIONS_FIRST_SEASON[:4])


def has_play_types(season: str) -> bool:
    """Whether the NBA publishes Synergy play types for `season`."""
    return int(season[:4]) >= int(PLAY_TYPES_FIRST_SEASON[:4])


def flat_zone(label: str) -> str:
    """A shot zone's header as a column prefix: "In The Paint (Non-RA)"
    becomes "IN_THE_PAINT_NON_RA"."""
    return re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").upper()


def fetch_player_shot_locations(season: str) -> pd.DataFrame:
    """Every player's field goals by zone for one season, as season totals:
    one row per player (a traded player's teams already added up). The
    answer has two header rows, the zone over FGM, FGA and FG_PCT; they are
    flattened to RESTRICTED_AREA_FGA and so on, and the player columns
    (under an empty zone) keep their own names. A zone he never shot from
    is null."""
    log.info("Fetching shot locations for %s ...", season)
    df = call_endpoint(
        leaguedashplayershotlocations.LeagueDashPlayerShotLocations,
        season=season,
        distance_range="By Zone",
        per_mode_detailed="Totals",
        season_type_all_star="Regular Season",
    )
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [
            "_".join(p for p in (flat_zone(str(zone)), str(stat)) if p) for zone, stat in df.columns
        ]
    df["season"] = season
    log.info("  %d shot-location rows", len(df))
    return df


# The Synergy play types, as the endpoint names them. OffRebound is
# putbacks; Misc is what fits nowhere else.
PLAY_TYPES = (
    "Isolation",
    "Transition",
    "PRBallHandler",
    "PRRollman",
    "Postup",
    "Spotup",
    "Handoff",
    "Cut",
    "OffScreen",
    "OffRebound",
    "Misc",
)


def fetch_player_play_types(season: str) -> pd.DataFrame:
    """Every player's offensive possessions by play type for one season, as
    season totals. One call per play type. The answer lists a player only in
    play types where he had 10 or more possessions, and a traded player once
    per team, so dbt adds the team rows up."""
    log.info("Fetching play types for %s (one call per play type) ...", season)
    frames = []
    for play_type in PLAY_TYPES:
        df = call_endpoint(
            synergyplaytypes.SynergyPlayTypes,
            season=season,
            per_mode_simple="Totals",
            player_or_team_abbreviation="P",
            play_type_nullable=play_type,
            type_grouping_nullable="offensive",
            season_type_all_star="Regular Season",
        )
        if not df.empty:
            frames.append(df)
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    out["season"] = season
    log.info("  %d play-type rows", len(out))
    return out


# The team pulls leave out putbacks (covered by offensive rebounding) and
# Misc (what fits nowhere else): 9 play types x offense and defense.
TEAM_PLAY_TYPES = tuple(p for p in PLAY_TYPES if p not in ("OffRebound", "Misc"))


def has_team_scouting(season: str) -> bool:
    """Whether `season` gets the team scouting pulls (SCOUTING_FIRST_SEASON on)."""
    return int(season[:4]) >= int(SCOUTING_FIRST_SEASON[:4])


def fetch_team_play_types(season: str) -> pd.DataFrame:
    """Every team's possessions by play type for one season, as season
    totals, on offense (what the team ran) and on defense (what opponents ran
    against it, and how well). One call per play type and side; SIDE says
    which."""
    log.info("Fetching team play types for %s (18 calls) ...", season)
    frames = []
    for grouping, side in (("offensive", "offense"), ("defensive", "defense")):
        for play_type in TEAM_PLAY_TYPES:
            df = call_endpoint(
                synergyplaytypes.SynergyPlayTypes,
                season=season,
                per_mode_simple="Totals",
                player_or_team_abbreviation="T",
                play_type_nullable=play_type,
                type_grouping_nullable=grouping,
                season_type_all_star="Regular Season",
            )
            if not df.empty:
                df["SIDE"] = side
                frames.append(df)
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    out["season"] = season
    log.info("  %d team play-type rows", len(out))
    return out


def fetch_team_shot_locations(season: str) -> pd.DataFrame:
    """Every team's field goals by zone for one season: its own shots (SIDE
    offense, the Base measure) and its opponents' (SIDE defense, the Opponent
    measure). The Opponent answer names its stats OPP_FGA and so on; the
    prefix is dropped so both sides share column names."""
    log.info("Fetching team shot locations for %s ...", season)
    frames = []
    for measure, side in (("Base", "offense"), ("Opponent", "defense")):
        df = call_endpoint(
            leaguedashteamshotlocations.LeagueDashTeamShotLocations,
            season=season,
            distance_range="By Zone",
            measure_type_simple=measure,
            per_mode_detailed="Totals",
            season_type_all_star="Regular Season",
        )
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [
                "_".join(
                    p for p in (flat_zone(str(zone)), str(stat).removeprefix("OPP_")) if p
                )
                for zone, stat in df.columns
            ]
        df["SIDE"] = side
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out["season"] = season
    log.info("  %d team shot-location rows", len(out))
    return out


def has_on_off(season: str) -> bool:
    """Whether the NBA publishes lineup-based on/off for `season`."""
    return int(season[:4]) >= int(ON_OFF_FIRST_SEASON[:4])


# What player_on_off keeps from each team's on and off result sets.
ON_OFF_COLS = [
    "TEAM_ID",
    "TEAM_ABBREVIATION",
    "VS_PLAYER_ID",
    "VS_PLAYER_NAME",
    "COURT_STATUS",
    "GP",
    "MIN",
    "DEF_RATING",
]


def fetch_player_on_off(season: str) -> pd.DataFrame:
    """Every team's defensive rating with each of its players on the floor
    and off it, as season totals: one row per team, player and court status
    ("On" or "Off"). One call per team; a traded player has a pair of rows
    for each team he played for."""
    log.info("Fetching on/off for %s (one call per team) ...", season)
    frames: list[pd.DataFrame] = []
    for team in static_teams.get_teams():
        on_off = call_endpoint_frames(
            teamplayeronoffsummary.TeamPlayerOnOffSummary,
            team_id=team["id"],
            season=season,
            measure_type_detailed_defense="Advanced",
            per_mode_detailed="Totals",
            season_type_all_star="Regular Season",
        )
        # Result set 0 is the team overall; 1 and 2 are the on and off rows.
        frames.extend(f[ON_OFF_COLS] for f in on_off[1:3] if not f.empty)
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=ON_OFF_COLS)
    df["season"] = season
    log.info("  %d on/off rows", len(df))
    return df


def fetch_player_bio(season: str) -> pd.DataFrame:
    """Every player ever (PlayerIndex, historical): position, height, weight,
    college, country and draft. One call."""
    log.info("Fetching player bio index ...")
    df = call_endpoint(playerindex.PlayerIndex, historical_nullable=1, season=season)
    log.info("  %d players", len(df))
    return df


# What the birthdate cache keeps from each CommonPlayerInfo answer.
BIRTHDATE_COLS = ["PERSON_ID", "BIRTHDATE", "SCHOOL", "COUNTRY"]


def accumulate_birthdates(bio: pd.DataFrame, cap: int | None) -> pd.DataFrame | None:
    """The birthdate file with up to `cap` uncached players added (every one
    when None), taken from `bio` (the PlayerIndex frame) for careers that
    reached BIRTHDATE_FIRST_YEAR.

    One CommonPlayerInfo call per player. A call that fails is logged and the
    player stays uncached, so the next run asks again. The file only grows,
    like play-by-play. Returns None when there is nothing new to write."""
    path = RAW_DIR / "player_birthdates.parquet"
    existing = pd.read_parquet(path) if is_valid_parquet(path) else None
    have = set(existing["PERSON_ID"].astype(int)) if existing is not None else set()
    to_year = pd.to_numeric(bio["TO_YEAR"], errors="coerce")
    wanted = bio.loc[to_year >= BIRTHDATE_FIRST_YEAR, "PERSON_ID"].astype(int)
    missing = [p for p in wanted if p not in have]
    if cap is not None:
        missing = missing[:cap]
    if not missing:
        log.info("Birthdates are up to date (%d players)", len(have))
        return None
    log.info("Fetching %d birthdates ...", len(missing))
    rows = []
    for pid in missing:
        try:
            rows.append(
                call_endpoint(commonplayerinfo.CommonPlayerInfo, player_id=pid)[BIRTHDATE_COLS]
            )
        except Exception as exc:  # one player's bad answer must not stop the run
            log.warning("  birthdate for player %s failed (%s): retried next run", pid, exc)
    if not rows:
        return None
    new = pd.concat(rows, ignore_index=True)
    combined = new if existing is None else pd.concat([existing, new], ignore_index=True)
    return combined.drop_duplicates("PERSON_ID", keep="first", ignore_index=True)


def fetch_teams() -> pd.DataFrame:
    # Static data bundled with nba_api - no API call.
    df = pd.DataFrame(static_teams.get_teams())
    log.info("Loaded %d teams from nba_api static data", len(df))
    return df


# --- Main ---------------------------------------------------------------------


class ShrinkRefusedError(Exception):
    """A re-fetch came back empty, or far smaller than the file it would replace."""


def write_parquet(
    df: pd.DataFrame, name: str, season: str | None = None, *, allow_shrink: bool = False
) -> Path:
    """Write to data/raw/{name}.parquet, or data/raw/{name}/{season}.parquet
    when a season is given (per-season partitioning for game logs).

    The write is atomic. For the SHRINK_GUARDED season files, replacing a
    readable file with an empty frame or one under SHRINK_GUARD_MIN_RATIO of
    its rows raises ShrinkRefusedError and leaves the file alone, unless
    allow_shrink.
    """
    path = RAW_DIR / name / f"{season}.parquet" if season else RAW_DIR / f"{name}.parquet"
    if season and name in SHRINK_GUARDED and not allow_shrink:
        existing = parquet_row_count(path)
        if suspicious_shrink(len(df), existing):
            raise ShrinkRefusedError(
                f"{name}/{season}: the re-fetch has {len(df)} rows, the file on disk {existing}"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_parquet(df, path)
    log.info(
        "Wrote %s (%d rows, %.1f KB)",
        path.relative_to(RAW_DIR),
        len(df),
        path.stat().st_size / 1024,
    )
    return path


def season_done(name: str, season: str) -> bool:
    """True when the season's file exists and reads as parquet. One that
    exists but doesn't read (say, from a write killed before writes were
    atomic) is logged and fetched again."""
    path = RAW_DIR / name / f"{season}.parquet"
    if is_valid_parquet(path):
        return True
    if path.exists():
        log.warning("%s/%s.parquet is unreadable - fetching it again", name, season)
    return False


def run(
    seasons: list[str],
    pbp_games: int | None,
    smoke_test: bool = False,
    force: bool = False,
    allow_shrink: bool = False,
    birthdate_cap: int | None = BIRTHDATE_MAX_NEW_PER_RUN,
) -> list[str]:
    """Ingest `seasons`. Returns the files the shrink guard refused to
    replace, as "name/season" - empty when everything was written.

    `birthdate_cap` is how many uncached players' birthdates to fetch: None
    for all of them (the one-off backfill), 0 for none."""
    latest = seasons[-1]
    refused: list[str] = []

    def save(df: pd.DataFrame, name: str, season: str | None = None) -> bool:
        """Write df; False when the shrink guard kept the existing file."""
        # Collected rather than raised, so one short answer doesn't stop the
        # rest of the run from landing.
        try:
            write_parquet(df, name, season, allow_shrink=allow_shrink)
        except ShrinkRefusedError as exc:
            log.error("%s - kept the existing file (rerun with --allow-shrink to accept)", exc)
            refused.append(f"{name}/{season}")
            return False
        return True

    if smoke_test:
        log.info("Smoke test: pulling team game logs for %s only", latest)
        df = fetch_team_game_logs(latest)
        if df.empty:
            raise SystemExit(f"Smoke test FAILED: no rows returned for {latest}")
        log.info(
            "Smoke test OK. Sample:\n%s",
            df[["GAME_DATE", "MATCHUP", "TEAM_ABBREVIATION", "PTS"]].head(),
        )
        return refused

    log.info("Ingesting %d season(s): %s .. %s", len(seasons), seasons[0], latest)
    team_logs_latest = None
    for i, season in enumerate(seasons, 1):
        # The latest season is always refreshed (it is still being played);
        # older seasons only fetch the datasets they are actually missing, so
        # adding a new dataset later does not re-pull everything else.
        stale = force or season == latest

        # stale and season are bound as defaults: needed() is only called
        # inside this iteration, but this keeps it safe if that ever changes.
        def needed(name: str, stale: bool = stale, season: str = season) -> bool:
            return stale or not season_done(name, season)

        wants_advanced = has_advanced_stats(season) and needed("player_advanced")
        # Schedule uses the same needed() gate as everything else, so it is
        # already covered by `stale`: the published schedule for the current
        # season changes (postponements, rescheduling), and `stale` is True
        # for the latest season regardless of what season_done() says. Do
        # not special-case it into always-fetch outside of needed() - that
        # would just duplicate the guarantee `stale` already gives.
        wants_schedule = needed("schedule")
        # Overall and rim tracking are fetched together, so either missing
        # file asks for both.
        wants_defend = has_defense_tracking(season) and (
            needed("player_defend_overall") or needed("player_defend_rim")
        )
        wants_hustle = has_hustle(season) and needed("player_hustle")
        wants_on_off = has_on_off(season) and needed("player_on_off")
        wants_shots = has_shot_locations(season) and needed("player_shot_locations")
        wants_play_types = has_play_types(season) and needed("player_play_types")
        wants_base = has_fouls_drawn(season) and needed("player_base")
        wants_team_scouting = has_team_scouting(season) and (
            needed("team_play_types") or needed("team_shot_locations")
        )
        if not (
            needed("player_game_logs")
            or needed("team_game_logs")
            or wants_advanced
            or wants_schedule
            or wants_defend
            or wants_hustle
            or wants_on_off
            or wants_shots
            or wants_play_types
            or wants_base
            or wants_team_scouting
        ):
            log.info("[%d/%d] %s already ingested - skipping", i, len(seasons), season)
            continue
        log.info("[%d/%d] %s", i, len(seasons), season)

        team_logs = None
        if needed("player_game_logs"):
            save(fetch_player_game_logs(season), "player_game_logs", season)
        if needed("team_game_logs"):
            team_logs = fetch_team_game_logs(season)
            if not save(team_logs, "team_game_logs", season):
                # The answer was refused as broken, so don't pick play-by-play
                # games from it: fall back to the file that was kept.
                team_logs = None
        if wants_advanced:
            save(fetch_player_advanced(season), "player_advanced", season)
            save(fetch_team_advanced(season), "team_advanced", season)
        elif not has_advanced_stats(season):
            log.info(
                "  no official advanced stats before %s - dbt derives them from box scores instead",
                ADVANCED_STATS_FIRST_SEASON,
            )
        if wants_schedule:
            save(fetch_schedule(season), "schedule", season)
        if wants_defend:
            save(fetch_player_defend(season, "Overall"), "player_defend_overall", season)
            save(fetch_player_defend(season, "Less Than 6Ft"), "player_defend_rim", season)
        if wants_hustle:
            save(fetch_player_hustle(season), "player_hustle", season)
        if wants_on_off:
            save(fetch_player_on_off(season), "player_on_off", season)
        if wants_shots:
            save(fetch_player_shot_locations(season), "player_shot_locations", season)
        if wants_play_types:
            save(fetch_player_play_types(season), "player_play_types", season)
        if wants_base:
            save(fetch_player_base(season), "player_base", season)
        if wants_team_scouting:
            save(fetch_team_play_types(season), "team_play_types", season)
            save(fetch_team_shot_locations(season), "team_shot_locations", season)
        if season == latest and team_logs is not None:
            team_logs_latest = team_logs

    save(fetch_players(latest), "players")
    save(fetch_teams(), "teams")
    bio = fetch_player_bio(latest)
    save(bio, "player_bio")

    # Play-by-play comes last, and only for the latest requested season (one
    # API call per game). It is the slow, flaky part of the run, so nothing
    # that matters waits behind it: by now the game logs, advanced stats,
    # schedule, players and teams are all on disk, and a play-by-play failure
    # only costs the games that didn't arrive (retried next run).
    if pbp_games != 0:
        if team_logs_latest is None:
            team_logs_latest = pd.read_parquet(RAW_DIR / "team_game_logs" / f"{latest}.parquet")
        game_ids = play_by_play_game_ids(team_logs_latest)
        if not game_ids:
            # current_season() rolls over on October 1, about three weeks
            # before opening night. Until then the new season has no games,
            # and the last season's play-by-play already on disk stays put.
            log.info("No games played yet in %s - skipping play-by-play", latest)
        else:
            pbp = accumulate_play_by_play(latest, game_ids, pbp_games)
            if pbp is not None:
                save(pbp, "play_by_play", latest)

    # Birthdates last of all: one call per player, like play-by-play, and the
    # one-off backfill runs for hours. Whatever arrived before a failure is
    # kept by the next run's merge.
    if birthdate_cap != 0:
        births = accumulate_birthdates(bio, birthdate_cap)
        if births is not None:
            save(births, "player_birthdates")

    if refused:
        log.error("Ingestion finished, but kept the old file for: %s", ", ".join(refused))
    else:
        log.info("Ingestion complete. Raw parquet files are in %s", RAW_DIR)
    return refused


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--season",
        default=current_season(),
        help="Season string like 2025-26 (default: current season)",
    )
    parser.add_argument(
        "--backfill",
        metavar="START_SEASON",
        help="Ingest every season from START_SEASON (e.g. 1979-80) "
        "through --season. Existing seasons are skipped.",
    )
    parser.add_argument(
        "--force", action="store_true", help="Re-fetch seasons even if their files already exist"
    )
    parser.add_argument(
        "--allow-shrink",
        action="store_true",
        help="Replace a season file even when the re-fetch is empty or over 20%% smaller",
    )
    parser.add_argument(
        "--pbp-games",
        type=int,
        default=PBP_MAX_NEW_GAMES_PER_RUN,
        help="Play-by-play: fetch at most this many games the latest season's "
        "file doesn't have yet, newest first (default: %(default)s, the cap the "
        "weekly refresh uses; 0 to skip)",
    )
    parser.add_argument(
        "--all-pbp",
        action="store_true",
        help="Pull play-by-play for every game in the latest season not yet stored (slow)",
    )
    parser.add_argument(
        "--birthdate-backfill",
        action="store_true",
        help="Fetch every uncached player's birthdate (one call each, about 2 hours "
        f"the first time) instead of at most {BIRTHDATE_MAX_NEW_PER_RUN} a run",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Single small API call to verify connectivity, no files written",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    seasons = season_range(args.backfill, args.season) if args.backfill else [args.season]
    refused = run(
        seasons,
        None if args.all_pbp else args.pbp_games,
        smoke_test=args.smoke_test,
        force=args.force,
        allow_shrink=args.allow_shrink,
        birthdate_cap=None if args.birthdate_backfill else BIRTHDATE_MAX_NEW_PER_RUN,
    )
    if refused:
        sys.exit(1)


if __name__ == "__main__":
    main()
