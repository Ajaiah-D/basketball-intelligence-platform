"""Starting Five, the Arcade's quick team game: five taps, one starting five,
one season. Nothing is scored until the team is whole.

Pure rules, no Streamlit. Player values and the team rating are the impact
model's (lib/sim.py); the season is 82 games against the last full season's
real teams.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd

from dashboard.lib import sim

SPOTS = (("G", "Guard"), ("G", "Guard"), ("F", "Forward"), ("F", "Forward"), ("C", "Center"))
OFFERS = 3
MIN_GAMES = 50
MIN_POINTS = 10.0  # names people have a chance of knowing
# The weakest quarter at each position is never offered. Played out 400 times
# a style, always taking the best of three wins about 63 games, picking blind
# 53 and always taking the worst 43; topping 73 wins happens under 1% of the
# time, so the real record is worth chasing.
OFFER_FLOOR = 0.25
BENCH = (0.0, 0.95)  # an average bench: impact, usage
AVERAGE = BENCH
RECORD_WINS = 73  # the 2015-16 Warriors, 73-9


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
        ranked = at.sort_values("impact", ascending=False, kind="stable")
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


def team_rating(starters: list[tuple[float, float]], meta: tuple[float, float, float]) -> float:
    """The net rating of five (impact, usage) starters and an average bench."""
    scale, offset, usage_total = meta
    team = [*starters, *[BENCH] * (sim.ROSTER_SIZE - sim.STARTERS)]
    net = sim.team_net_rating(
        [i for i, _ in team], [u for _, u in team], scale, offset, usage_total
    )
    return float(sim.soft_cap(net))


def expected_wins(net: float, league: np.ndarray) -> float:
    return sim.SEASON_GAMES * float(np.mean([sim.win_prob(net, other) for other in league]))


def review(
    players: pd.DataFrame,
    picks: list[int],
    offers: list[list[int]],
    league: np.ndarray,
    meta: tuple[float, float, float],
) -> list[Pick]:
    """Each starter's worth, in the order they were picked: the wins he adds
    to an otherwise average team. Not to this team, where a star beside four
    others would seem to add nothing."""
    average = expected_wins(team_rating([AVERAGE] * sim.STARTERS, meta), league)
    names = players["player"].to_dict()
    impact, usage = players["impact"].to_dict(), players["usage"].to_dict()

    def worth(label: int) -> int:
        team = [(float(impact[label]), float(usage[label])), *[AVERAGE] * (sim.STARTERS - 1)]
        return round(expected_wins(team_rating(team, meta), league) - average)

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
