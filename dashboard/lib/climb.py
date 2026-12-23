"""The Climb, the Arcade's quick team game: take one of three players, and the
team plays a best-of-seven against a real NBA team straight away. Win and the
next one is better; lose twice and the run is over.

Pure rules, no Streamlit. Player values and the team rating are the impact
model's (lib/sim.py), the opponents are real team-seasons with their real net
ratings, and a series is seven coin flips weighted by the gap between the two.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import numpy as np
import pandas as pd

from dashboard.lib import sim

# The net ratings the rungs aim for, from a poor team to an all-time great.
# Played out 500 times per style: always taking the best of the three clears
# the climb about one run in three, taking the biggest box score one in five,
# and picking blind one in twelve.
LADDER = (-8.0, -5.0, -2.0, 1.0, 4.0, 6.5, 9.0, 12.0)
RUNGS = len(LADDER)
LOSSES_ALLOWED = 2  # the second one ends the run
# Each rung draws from this many real teams nearest its rating, so runs differ.
RUNG_CHOICES = 14
OFFERS = 3
MIN_GAMES = 50
MIN_POINTS = 8.0  # names people have a chance of knowing
OFFER_FLOOR = 0.3  # the bottom of the pool is never offered
# Who fills the spots you haven't picked yet: a little below average.
FILLER = (-0.8, 0.85)  # impact, usage
WINS_NEEDED = 4


class Series(NamedTuple):
    wins: int
    losses: int

    @property
    def won(self) -> bool:
        return self.wins == WINS_NEEDED


def player_pool(impact: pd.DataFrame) -> pd.DataFrame:
    """Who can be offered: regulars who scored a bit, best impact first."""
    keep = (impact["gp"] >= MIN_GAMES) & (impact["ppg"] >= MIN_POINTS)
    ranked = impact[keep].sort_values("impact", ascending=False, kind="stable")
    return ranked.head(round(len(ranked) * (1 - OFFER_FLOOR))).reset_index(drop=True)


def pick_opponents(teams: pd.DataFrame, rng: np.random.Generator) -> list[dict[str, Any]]:
    """One real team-season per rung, none twice, each better than the last."""
    left = teams.dropna(subset=["net_rating"]).reset_index(drop=True)
    chosen: list[dict[str, Any]] = []
    for target in LADDER:
        near = (left["net_rating"] - target).abs().sort_values(kind="stable").index[:RUNG_CHOICES]
        label = near[int(rng.integers(len(near)))]
        chosen.append({str(k): v for k, v in left.loc[label].to_dict().items()})
        left = left.drop(index=label)
    return sorted(chosen, key=lambda t: float(t["net_rating"]))


def offer(pool: pd.DataFrame, taken: set[int], rng: np.random.Generator) -> list[int]:
    """Pool labels of three different players, none already on the team."""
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


def team_rating(rows: pd.DataFrame, meta: tuple[float, float, float]) -> float:
    """The team's net rating: your best eight, the best five starting, with
    fillers in the spots you haven't picked for."""
    scale, offset, usage_total = meta
    team = [(float(i), float(u)) for i, u in zip(rows["impact"], rows["usage"], strict=True)]
    team += [FILLER] * max(0, sim.ROSTER_SIZE - len(team))
    team = sorted(team, reverse=True)[: sim.ROSTER_SIZE]
    net = sim.team_net_rating(
        [i for i, _ in team], [u for _, u in team], scale, offset, usage_total
    )
    return float(sim.soft_cap(net))


def series_odds(ours: float, theirs: float) -> float:
    """The chance of winning the best-of-seven."""
    p = sim.win_prob(ours, theirs)
    # Win the fourth game after losing 0, 1, 2 or 3: 1, 4, 10 and 20 ways.
    return sum(ways * p**4 * (1 - p) ** lost for lost, ways in enumerate((1, 4, 10, 20)))


def play_series(ours: float, theirs: float, rng: np.random.Generator) -> Series:
    p = sim.win_prob(ours, theirs)
    wins = losses = 0
    while max(wins, losses) < WINS_NEEDED:
        if rng.random() < p:
            wins += 1
        else:
            losses += 1
    return Series(wins, losses)
