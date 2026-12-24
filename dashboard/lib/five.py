"""Starting Five, the Arcade's quick team game: five taps, one starting five,
one season. Nothing is scored until the team is whole.

Pure rules, no Streamlit. Player values are the impact model's (lib/sim.py).
A team is the sum of its players' value, and its record is what that would
typically win in an 82-game season.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from dashboard.lib import sim

SPOTS = (("G", "Guard"), ("G", "Guard"), ("F", "Forward"), ("F", "Forward"), ("C", "Center"))
OFFERS = 3
MIN_GAMES = 50
MIN_POINTS = 10.0  # names people have a chance of knowing
# The weakest quarter at each position is never offered. Played out 4,000 times,
# always taking the best of three wins 61 games at the median, picking blind 50
# and always taking the worst 40, so 60 is a fair goal. 73 is about 1 in 1,000.
OFFER_FLOOR = 0.25
# What describes how a team plays. None of it changes the record: once the
# players' value is counted, none of these moved how good real teams were
# (tested on 776, see ml/player_impact.py).
SHAPE = ("rebounding", "rim_protection", "passing", "threes")
SIMILAR = 3
CLOSE = 1.5  # points of net rating that count as much as one typical gap in a skill
# Wins from net rating, fitted to the 773 full 82-game seasons since 1996-97
# (off by 2.4 wins on average; +11 is 66 wins, +16 is 73).
WIN_CURVE = 0.132
# The best real teams reach about +13. Past +10 the rating bends towards +20,
# so a five of all-time seasons can beat 73-9, but only just.
KNEE, CEILING = 10.0, 20.0
LUCK = 3  # the most wins a season can swing; the page always shows both numbers
GOAL_WINS = 60
RECORD_WINS = 73  # the 2015-16 Warriors, 73-9


class Model(NamedTuple):
    """Net rating = scale x (value on the floor - an average rotation's).
    The scale is the impact model's (its meta table)."""

    scale: float
    average: float  # value of the average player in a real team's rotation


class Pick(NamedTuple):
    """What one starter was worth: the wins he adds to an average team, and
    the best player offered beside him, if that was someone else."""

    player: str
    wins: int
    better: str | None
    better_by: int


def position_pools(players: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Who can be offered at each position ("G-F" plays both), as rows of
    `players`, which needs a `position` column."""
    regulars = players[(players["gp"] >= MIN_GAMES) & (players["ppg"] >= MIN_POINTS)]
    pools = {}
    for letter in {letter for letter, _ in SPOTS}:
        at = regulars[regulars["position"].fillna("").str.contains(letter)]
        ranked = at.sort_values("value", ascending=False, kind="stable")
        pools[letter] = ranked.head(round(len(ranked) * (1 - OFFER_FLOOR)))
    return pools


def offer(pool: pd.DataFrame, taken: set[int], rng: np.random.Generator) -> list[int]:
    """Row labels of three different players, none already on the team."""
    free = pool[~pool["player_id"].isin(taken)]
    labels: list[int] = []
    seen: set[int] = set()
    for i in rng.permutation(len(free)):
        player = int(free["player_id"].iloc[int(i)])
        if player not in seen:
            seen.add(player)
            labels.append(int(free.index[int(i)]))
        if len(labels) == OFFERS:
            break
    return labels


def on_floor(starters: list[float], bench: float) -> float:
    """What the five starters and a bench of `bench` players add up to over a
    game, by minutes, counted as five on the floor."""
    team = [*starters, *[bench] * (sim.ROSTER_SIZE - sim.STARTERS)]
    return float(sim.rotation_weights() @ np.array(team, dtype=float))


def rating(values: list[float], model: Model) -> float:
    """Net rating of five starters with an average bench."""
    return float(
        sim.soft_cap(
            model.scale * (on_floor(values, model.average) - sim.STARTERS * model.average),
            KNEE,
            CEILING,
        )
    )


def expected_wins(net: float) -> float:
    return sim.SEASON_GAMES / (1 + math.exp(-WIN_CURVE * net))


def record(values: list[float], model: Model) -> int:
    """The wins this five would typically get in 82 games, before any luck."""
    return round(expected_wins(rating(values, model)))


def with_luck(typical: int, rng: np.random.Generator) -> int:
    """One season's wins: the typical ones, give or take LUCK."""
    swing = int(rng.integers(-LUCK, LUCK + 1))
    return min(max(typical + swing, 0), sim.SEASON_GAMES)


def similar_teams(
    teams: pd.DataFrame, value: float, shape: dict[str, float], model: Model
) -> pd.DataFrame:
    """The real teams most like this one: as good, and built the same way."""
    gap = ((teams["value"] - value) * model.scale / CLOSE) ** 2
    for skill in SHAPE:
        gap = gap + ((teams[skill] - shape[skill]) / teams[skill].std()) ** 2
    return teams.loc[gap.sort_values(kind="stable").index[:SIMILAR]]


def ahead_of(teams: pd.DataFrame, skill: str, amount: float) -> int:
    """The share of real teams with less of a skill, in percent."""
    return round(100 * float((teams[skill] < amount).mean()))


def review(
    players: pd.DataFrame,
    picks: list[int],
    offers: list[list[int]],
    model: Model,
) -> list[Pick]:
    """Each starter's worth, in the order they were picked: the wins he adds
    to an otherwise average team. Not to this team, where a star beside four
    others would seem to add nothing."""
    names, value = players["player"].to_dict(), players["value"].to_dict()
    others = [model.average] * (sim.STARTERS - 1)
    average = expected_wins(rating([model.average, *others], model))

    def worth(label: int) -> int:
        return round(expected_wins(rating([float(value[label]), *others], model)) - average)

    out = []
    for label, offered in zip(picks, offers, strict=True):
        mine, best = worth(label), max(offered, key=worth)
        gain = worth(best) - mine
        out.append(
            Pick(str(names[label]), mine, str(names[best]) if gain > 0 else None, max(gain, 0))
        )
    return out


def closest_team(teams: pd.DataFrame, wins: int) -> pd.Series:
    """The strongest real 82-game team with that record, or the nearest to it."""
    full = teams[teams["wins"] + teams["losses"] == sim.SEASON_GAMES]
    gap = (full["wins"] - wins).abs()
    near = full[gap == gap.min()]
    return near.sort_values("net_rating", ascending=False).iloc[0]
