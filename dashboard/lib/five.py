"""Starting Five, the Arcade's quick team game: five taps, one starting five,
one season. Nothing is scored until the team is whole.

Pure rules, no Streamlit. Player values are the impact model's (lib/sim.py).
How they add up to a team is learned from real teams (lineup_model); the season
is 82 games against the last full season's.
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
# (impact, usage, rebounding against his season's average, in standard deviations)
Player = tuple[float, float, float]
BENCH: Player = (0.0, 0.95, 0.0)  # an average bench
AVERAGE = BENCH
# What the net rating is built from. Tested on the 892 team-seasons from
# 1996-97 to 2025-26, predicting each season from the others: talent alone
# explains 63% of the differences between teams, all three 71%. Adding
# shooters, a lead passer, a rim protector, height or star power on top
# moved that by half a point at most, so they are left out.
PARTS = ("talent", "ball_use", "rebounding")
SIMILAR = 3
RECORD_WINS = 73  # the 2015-16 Warriors, 73-9


class Model(NamedTuple):
    """Net rating = base + weights . PARTS, with the range and the average of
    the real teams it was learned from."""

    base: float
    weights: np.ndarray
    low: np.ndarray
    high: np.ndarray
    mean: np.ndarray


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


def lineup_model(teams: pd.DataFrame) -> Model:
    """How a real team's net rating follows from its players, by least squares
    on every team-season in `teams` (net_rating and the PARTS columns)."""
    parts = teams[list(PARTS)].to_numpy(dtype=float)
    x = np.column_stack([np.ones(len(parts)), parts])
    coef, *_ = np.linalg.lstsq(x, teams["net_rating"].to_numpy(dtype=float), rcond=None)
    return Model(float(coef[0]), coef[1:], parts.min(axis=0), parts.max(axis=0), parts.mean(axis=0))


def profile(starters: list[Player]) -> np.ndarray:
    """The team's PARTS: its five starters and an average bench, by minutes."""
    team = np.array([*starters, *[BENCH] * (sim.ROSTER_SIZE - sim.STARTERS)], dtype=float)
    return sim.rotation_weights() @ team


def rating(parts: np.ndarray, model: Model) -> float:
    """Net rating for a profile. Ball use and rebounding stop at the most
    extreme real team: past it there is nothing to learn from."""
    held = np.clip(parts, model.low, model.high)
    held[0] = parts[0]  # talent may go past any real team; the cap handles it
    return float(sim.soft_cap(model.base + float(held @ model.weights)))


def expected_wins(net: float, league: np.ndarray) -> float:
    return sim.SEASON_GAMES * float(np.mean([sim.win_prob(net, other) for other in league]))


def part_wins(parts: np.ndarray, model: Model, league: np.ndarray) -> list[int]:
    """Wins each part is worth against having the average real team's."""
    full = expected_wins(rating(parts, model), league)
    out = []
    for k in range(len(PARTS)):
        plain = parts.copy()
        plain[k] = model.mean[k]
        out.append(round(full - expected_wins(rating(plain, model), league)))
    return out


def similar_teams(teams: pd.DataFrame, parts: np.ndarray, model: Model) -> pd.DataFrame:
    """The real teams built most like this one: nearest on the three parts,
    each counted by how much it moves the net rating."""
    gap = (teams[list(PARTS)].to_numpy(dtype=float) - parts) * model.weights
    nearest = np.argsort((gap**2).sum(axis=1), kind="stable")[:SIMILAR]
    return teams.iloc[nearest]


def review(
    players: pd.DataFrame,
    picks: list[int],
    offers: list[list[int]],
    league: np.ndarray,
    model: Model,
) -> list[Pick]:
    """Each starter's worth, in the order they were picked: the wins he adds
    to an otherwise average team. Not to this team, where a star beside four
    others would seem to add nothing."""
    average = expected_wins(rating(profile([AVERAGE] * sim.STARTERS), model), league)
    names = players["player"].to_dict()

    def worth(label: int) -> int:
        team = [*values(players, [label]), *[AVERAGE] * (sim.STARTERS - 1)]
        return round(expected_wins(rating(profile(team), model), league) - average)

    out = []
    for label, offered in zip(picks, offers, strict=True):
        mine, best = worth(label), max(offered, key=worth)
        gain = worth(best) - mine
        out.append(
            Pick(str(names[label]), mine, str(names[best]) if gain > 0 else None, max(gain, 0))
        )
    return out


def values(players: pd.DataFrame, labels: list[int]) -> list[Player]:
    """(impact, usage, rebounding) of these rows."""
    rows = players.loc[labels, ["impact", "usage", "rebounding"]].to_numpy(dtype=float)
    return [(float(i), float(u), float(r)) for i, u, r in rows]


def closest_team(teams: pd.DataFrame, wins: int) -> pd.Series:
    """The strongest real 82-game team with that record, or the nearest to it."""
    full = teams[teams["wins"] + teams["losses"] == sim.SEASON_GAMES]
    gap = (full["wins"] - wins).abs()
    near = full[gap == gap.min()]
    return near.sort_values("net_rating", ascending=False).iloc[0]
