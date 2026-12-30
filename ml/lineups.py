"""Who is likely to play tonight, and for how many minutes, from box scores.

No injury report is read. A player is on a team's roster if his latest box
score was with that team, and his chance of playing comes from how often and
how recently he has played. So a player ruled out this morning still counts
until he has missed a game, and a traded player still counts for his old
team until he appears for the new one.

candidate_table walks the games date by date and writes down, for each side
of each game, what was known the day before about each player on the roster.
fit_availability turns that into a chance of playing and the minutes he gets
if he does. share_minutes makes each side add up to a full game.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

from ml import lineup_config as cfg
from ml.team_ratings import date_blocks, day_numbers, season_years

log = logging.getLogger(__name__)

BOX_STATS = [
    "points",
    "field_goals_attempted",
    "free_throws_attempted",
    "three_pointers_made",
    "three_pointers_attempted",
    "offensive_rebounds",
    "defensive_rebounds",
    "assists",
    "steals",
    "blocks",
    "turnovers",
    "personal_fouls",
    "field_goals_made",
]

# What the chance of playing is fitted on. The order is part of the model:
# equal splits in the trees are broken by column position.
PLAY_FEATURES = [
    "fast_minutes",  # recent minutes per game played, 4-game half-life
    "slow_minutes",  # the same, 15-game half-life
    "minutes_weight",  # how many games are behind slow_minutes
    "last_minutes",
    "career_games",
    "days_since_played",
    "seasons_since_played",
    "games_missed",  # team games missed in a row, this season
    "play_rate",  # recent share of team games played
    "seen_this_season",
    "games_on_roster",
    "team_games",  # the team's games so far this season
    "back_to_back",
    "team_days_rest",
    "b2b_sit_rate",  # how often he sits the second night of a back-to-back
    "age",
]
# Minutes given that he plays: team rest and the sit rate add nothing.
MINUTES_FEATURES = [c for c in PLAY_FEATURES if c not in ("team_days_rest", "b2b_sit_rate")]

# One row per candidate per side of a game. `game` is the row in `games`,
# `side` +1 home and -1 away, `player` the position in the sorted player ids.
# on_roster is 0 for someone who played without being on the roster yet: the
# player ratings learn from him, but no prediction may see him.
_KEYS = ["game", "side", "player", "on_roster", "played", "minutes", "plus_minus"]
_SUMS = [f"sum_{s}" for s in BOX_STATS] + ["sum_minutes"]
_LEAGUE = [f"league_{s}" for s in BOX_STATS]
TABLE_COLUMNS = _KEYS + PLAY_FEATURES + _SUMS + _LEAGUE

_LONG_AGO = -(10**6)  # a day number before any game


class _League:
    """Everything box scores have said so far, about every player and team."""

    def __init__(self, birth_days: np.ndarray) -> None:
        n = len(birth_days)
        self.birth_days = birth_days  # NaN when unknown
        # Per player. Stat sums (minutes last) fade by the day and are stored
        # as of the player's own last game.
        self.sums = np.zeros((n, len(BOX_STATS) + 1))
        self.last_day = np.full(n, _LONG_AGO)
        self.last_season = np.full(n, -1)
        self.minutes = np.zeros((n, 2))  # fast and slow weighted sums
        self.weights = np.zeros((n, 2))
        self.last_minutes = np.zeros(n)
        self.career_games = np.zeros(n)
        self.play_rate = np.zeros(n)
        self.games_missed = np.zeros(n)
        self.games_on_roster = np.zeros(n)
        self.seen = np.zeros(n, dtype=bool)
        self.b2b_games = np.zeros(n)
        self.b2b_sat = np.zeros(n)
        self.team_of: dict[int, int] = {}
        # Per team.
        self.rosters: dict[int, set[int]] = {}
        self.team_games: dict[int, int] = {}
        self.team_last_day: dict[int, int] = {}
        self.team_season: dict[int, int] = {}
        # The league's own stat sums, for rates relative to the league.
        self.league = np.zeros(len(BOX_STATS) + 1)
        self.league_day = 0

    def roster(self, team: int, season: int) -> np.ndarray:
        """The team's players, sorted. A new season starts its counters over:
        last year's players are still on the roster, but not seen yet."""
        players = np.array(sorted(self.rosters.get(team, ())), dtype=int)
        if self.team_season.get(team) != season:
            self.team_season[team] = season
            self.team_games[team] = 0
            self.team_last_day[team] = _LONG_AGO
            self.seen[players] = False
            self.games_missed[players] = 0
        return players

    def describe(
        self, team: int, players: np.ndarray, on_roster: np.ndarray, day: int, season: int
    ) -> np.ndarray:
        """PLAY_FEATURES, _SUMS and _LEAGUE for these players on this day."""
        p, n = players, len(players)
        rest = day - self.team_last_day[team]
        faded = self.sums[p] * (0.5 ** ((day - self.last_day[p]) / cfg.STAT_HALF_LIFE))[:, None]
        league = self.league[:-1] / max(self.league[-1], 1.0)
        return np.column_stack(
            [
                self.minutes[p] / np.maximum(self.weights[p], 1e-9),
                self.weights[p, 1],
                self.last_minutes[p],
                np.minimum(self.career_games[p], 2000),
                np.minimum(day - self.last_day[p], 1000),
                season - self.last_season[p],
                np.where(on_roster, self.games_missed[p], -1),
                np.where(on_roster, self.play_rate[p], 0),
                np.where(on_roster, self.seen[p], 0),
                np.where(on_roster, self.games_on_roster[p], 0),
                np.full(n, self.team_games[team]),
                np.full(n, rest == 1),
                np.full(n, min(rest, 10)),
                (self.b2b_sat[p] + 0.5) / (self.b2b_games[p] + 5),
                np.clip((day - self.birth_days[p]) / 365.25, 15, 50),
                faded,
                np.tile(league, (n, 1)),
            ]
        )

    def record(
        self, team: int, roster: np.ndarray, who: np.ndarray, box: np.ndarray, day: int, season: int
    ) -> None:
        """Learn from one side's box score: `who` played, with `box` their
        BOX_STATS and minutes, row for row."""
        joined = np.setdiff1d(who, roster)
        for player in joined.tolist():
            old = self.team_of.get(player)
            if old is not None:
                self.rosters[old].discard(player)
            self.team_of[player] = team
            self.rosters.setdefault(team, set()).add(player)
        self.play_rate[joined] = 0.5
        self.games_on_roster[joined] = 0

        everyone = np.r_[roster, joined]
        did_play = np.isin(everyone, who)
        absent = everyone[~did_play]
        self.play_rate[everyone] *= cfg.PLAY_RATE_DECAY
        self.play_rate[who] += 1 - cfg.PLAY_RATE_DECAY
        self.games_on_roster[everyone] += 1
        self.games_missed[absent] += 1
        self.games_missed[who] = 0
        self.seen[who] = True
        if day - self.team_last_day[team] == 1:
            # Of those who played last night, who sat tonight.
            tired = self.last_day[everyone] == day - 1
            self.b2b_games[everyone[tired]] += 1
            self.b2b_sat[everyone[tired & ~did_play]] += 1

        minutes = box[:, -1]
        half_lives = np.array([cfg.FAST_MINUTES_HALF_LIFE, cfg.SLOW_MINUTES_HALF_LIFE])
        keep = 0.5 ** (1 / half_lives)
        self.minutes[who] = self.minutes[who] * keep + minutes[:, None]
        self.weights[who] = self.weights[who] * keep + 1
        fade = 0.5 ** ((day - self.last_day[who]) / cfg.STAT_HALF_LIFE)
        self.sums[who] = self.sums[who] * fade[:, None] + box
        self.last_minutes[who] = minutes
        self.career_games[who] += 1
        self.last_day[who] = day
        self.last_season[who] = season

        self.team_games[team] += 1
        self.team_last_day[team] = day
        unseen = ~self.seen[everyone] & (self.team_games[team] > cfg.MAX_UNSEEN_TEAM_GAMES)
        gone = everyone[unseen | (self.games_missed[everyone] > cfg.MAX_GAMES_MISSED)]
        for player in gone.tolist():
            self.rosters[team].discard(player)
            del self.team_of[player]

    def record_league(self, box: np.ndarray, day: int) -> None:
        fade = 0.5 ** ((day - self.league_day) / cfg.LEAGUE_HALF_LIFE)
        self.league = self.league * fade + box.sum(axis=0)
        self.league_day = day


def candidate_table(
    games: pd.DataFrame, box: pd.DataFrame, birthdates: pd.Series
) -> tuple[pd.DataFrame, np.ndarray]:
    """TABLE_COLUMNS plus `season` (years since the first player season) for
    every candidate of every game, and the sorted player ids.

    `games` starts at FIRST_PLAYER_SEASON. `box` holds player box scores of
    games with a result; `birthdates` maps player id to birthdate. A side
    without a box score (a game not played yet, or one whose box score is
    late) is described but teaches nothing: treating it as "nobody played"
    would mark the whole roster absent.
    """
    ids = np.unique(box["player_id"].to_numpy())
    born = birthdates.reindex(ids)
    birth_days = np.where(born.isna(), np.nan, day_numbers(born).astype(float))
    state = _League(birth_days)

    row_of = pd.Series(np.arange(len(games)), index=games["game_id"].to_numpy())
    box_game = row_of.loc[box["game_id"]].to_numpy()
    order = np.argsort(box_game, kind="stable")
    box_game = box_game[order]
    box_team = box["team_id"].to_numpy()[order]
    box_player = np.searchsorted(ids, box["player_id"].to_numpy())[order]
    stats = box[[*BOX_STATS, "minutes_played"]].astype(float).fillna(0.0).to_numpy()[order]
    plus_minus = box["plus_minus"].astype(float).fillna(0.0).to_numpy()[order]
    first = np.searchsorted(box_game, np.arange(len(games) + 1))

    days = day_numbers(games["game_date"])
    seasons = season_years(games["season"]) - int(cfg.FIRST_PLAYER_SEASON[:4])
    sides = list(zip(games["home_team_id"].tolist(), games["away_team_id"].tolist(), strict=True))
    has_result = games["margin"].notna().to_numpy()

    out: list[np.ndarray] = []
    for start, stop in date_blocks(days):
        day, season = int(days[start]), int(seasons[start])
        to_record = []
        for i in range(start, stop):
            game_rows = np.arange(first[i], first[i + 1])
            for side, team in zip((1, -1), sides[i], strict=True):
                rows = game_rows[box_team[game_rows] == team]
                who = box_player[rows]
                roster = state.roster(team, season)
                players = np.r_[roster, np.setdiff1d(who, roster)]
                on_roster = np.arange(len(players)) < len(roster)
                at = pd.Index(players).get_indexer(who) if len(who) else who
                result = np.zeros((len(players), 3))  # played, minutes, plus-minus
                result[at, 0] = 1
                result[at, 1] = stats[rows, -1]
                result[at, 2] = plus_minus[rows]
                key = np.empty((len(players), 4))
                key[:, 0], key[:, 1], key[:, 2], key[:, 3] = i, side, players, on_roster
                out.append(
                    np.hstack([key, result, state.describe(team, players, on_roster, day, season)])
                )
                if len(rows):
                    to_record.append((team, roster, who, rows))
                else:
                    # No box score, but the date still counts for rest.
                    state.team_last_day[team] = day
        # Learn from the date only after every game on it has been described.
        for team, roster, who, rows in to_record:
            state.record(team, roster, who, stats[rows], day, season)
        state.record_league(stats[first[start] : first[stop]], day)

    late = int((has_result & (np.diff(first) == 0)).sum())
    if late:
        log.warning("%d games have a result but no player box score; lineups skip them", late)
    table = pd.DataFrame(
        np.vstack(out).astype(np.float32) if out else np.empty((0, len(TABLE_COLUMNS)), np.float32),
        columns=TABLE_COLUMNS,
    )
    # float32 holds the features; row numbers are exact in it up to 16 million.
    table = table.astype({"game": np.int64, "side": np.int64, "player": np.int64})
    return table.assign(season=seasons[table["game"].to_numpy()]), ids


# -- chance of playing, and minutes -------------------------------------------------


def _tree_settings(iterations: int, leaves: int) -> dict:
    return {
        "max_iter": iterations,
        "learning_rate": 0.08,
        "max_leaf_nodes": leaves,
        "min_samples_leaf": 200,
        "l2_regularization": 5,
        "early_stopping": False,
        "random_state": 0,
    }


def fit_availability(table: pd.DataFrame) -> pd.DataFrame:
    """`table` with play_chance (0 for a player not on the roster: nothing
    known the day before points to him) and minutes_if_plays.

    Each season is fitted on the five before it. The first two seasons have
    nothing to be fitted on: play_chance is 0 there and minutes_if_plays the
    recent average, and the final fit leaves them out."""
    season = table["season"].to_numpy()
    on_roster = table["on_roster"].to_numpy() == 1
    played = table["played"].to_numpy() == 1
    minutes = table["minutes"].to_numpy()
    X_play = table[PLAY_FEATURES].to_numpy(np.float32)
    X_minutes = table[MINUTES_FEATURES].to_numpy(np.float32)
    chance = np.zeros(len(table), dtype=np.float32)
    expected = table["slow_minutes"].to_numpy(copy=True)
    for year in range(cfg.UNFITTED_SEASONS, int(season.max()) + 1 if len(season) else 0):
        train = (season < year) & (season >= max(1, year - cfg.AVAILABILITY_WINDOW))
        now = season == year
        if not now.any():
            continue
        classifier = HistGradientBoostingClassifier(**_tree_settings(150, 24))
        classifier.fit(X_play[train & on_roster], played[train & on_roster])
        chance[now] = classifier.predict_proba(X_play[now])[:, 1]
        regressor = HistGradientBoostingRegressor(**_tree_settings(120, 16))
        regressor.fit(X_minutes[train & played], minutes[train & played])
        expected[now] = regressor.predict(X_minutes[now])
    chance[~on_roster] = 0.0
    return table.assign(play_chance=chance, minutes_if_plays=np.clip(expected, 1, 42))


def side_index(table: pd.DataFrame) -> np.ndarray:
    """2 x game for the home side, 2 x game + 1 for the visitors."""
    return table["game"].to_numpy() * 2 + (table["side"].to_numpy() < 0)


def share_minutes(
    chance: np.ndarray, if_plays: np.ndarray, side: np.ndarray, sides: int
) -> np.ndarray:
    """Expected minutes per player, adding up to TEAM_MINUTES on each side.

    A side whose expected minutes come out too high is scaled down. One that
    comes out short hands the rest to players in proportion to the room each
    has left and, by a square root, to how much he already plays: a missing
    star's minutes go mostly to the rotation, not to the end of the bench.
    A side with no known players gets all zeros, an average team."""
    expected = chance * if_plays
    total = np.bincount(side, expected, sides)[side]
    short = cfg.TEAM_MINUTES - total
    room = chance * np.maximum(cfg.MAX_PLAYER_MINUTES - if_plays, 0) * np.sqrt(if_plays)
    all_room = np.bincount(side, room, sides)[side]
    scaled = expected * np.where(total > 0, cfg.TEAM_MINUTES / np.maximum(total, 1), 0)
    filled = expected + short * room / np.maximum(all_room, 1e-6)
    return np.where(short > 0, filled, scaled)


def lineup_difference(
    values: np.ndarray, minutes: np.ndarray, side: np.ndarray, games: int
) -> np.ndarray:
    """Home minus visitors, per game: each column of `values` (per 48
    minutes) summed over each side's lineup, weighted by minutes."""
    totals = np.column_stack(
        [np.bincount(side, column * minutes / 48, 2 * games) for column in values.T]
    )
    return totals[0::2] - totals[1::2]
