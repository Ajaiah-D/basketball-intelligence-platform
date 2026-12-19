"""Team scouting logic: a team's weaknesses, who can punish them, and the
labels the Scouting tab prints. Pure pandas, no Streamlit, no SQL: the data
module reads mart_team_style, mart_player_skill and the player games, and
this module only reasons over those frames.

The idea: every weakness has a strength that exploits it, and a threat needs
both. Two directions:
  their_offense  our defense allows a lot on a skill, and they do it often and well
  their_defense  we lean on a skill on offense, and their defense takes it away
                 (or we turn it over and they force turnovers; not forcing
                 turnovers is a missed chance, not a weakness to punish)

A threat passes two checks. The team check: they do it often and well. The
personnel check: their current rotation has players capable at it. Labels:
  Real threat        team check passes, 2+ capable rotation players
  Star-dependent     team check passes, exactly 1 capable
  Latent             team check fails, 2+ capable
  No threat          otherwise
  Team-level threat  team check passes with 0 capable players, or where no
                     player data exists (the their_defense direction for play
                     types and zones)

Every threshold below is a starting value the backtest will tune.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

WEAKNESS_MAX = 35.0  # defensive efficiency percentile at or below: a weakness
RELIANCE_MIN = 65.0  # offensive frequency percentile at or above: a reliance
TEAM_FREQ_MIN = 60.0  # team check: they do it often
TEAM_EFF_MIN = 50.0  # team check: and at least league-average well
DEFENSE_STRENGTH_MIN = 65.0  # their defense takes a skill away
ROTATION_MPG = 15.0
ROTATION_GAMES = 10
CAPABLE_MIN = 60.0
EARLY_SEASON_GAMES = 15
COLLISION_MIN_POSS_PG = 12.0  # they run the play type this many times a game
COLLISION_LEAK_MIN = 0.05  # we allow this much above league points per possession

REAL = "Real threat"
STAR = "Star-dependent"
LATENT = "Latent"
NONE = "No threat"
TEAM_LEVEL = "Team-level threat"

SKILL_NAMES = {
    "isolation": "Isolation",
    "transition": "Transition",
    "prballhandler": "P&R ball-handler",
    "prrollman": "P&R roll man",
    "postup": "Post-up",
    "spotup": "Spot-up",
    "handoff": "Handoff",
    "cut": "Cut",
    "offscreen": "Off-screen",
    "restricted_area": "Shots at the rim",
    "paint": "Paint (non-rim)",
    "mid_range": "Mid-range",
    "corner_three": "Corner threes",
    "above_break_three": "Above-the-break threes",
    "offensive_rebounding": "Offensive rebounding",
    "turnovers": "Turnovers",
    "free_throws": "Free throws",
}

# What each skill is called as a strength or a weakness, by side. "Cut" alone
# doesn't say whether a team scores on cuts or stops them; these do.
SIDE_NAMES = {
    "offense": {
        "isolation": "Scoring in isolation",
        "transition": "Scoring in transition",
        "prballhandler": "P&R ball-handler scoring",
        "prrollman": "P&R roll-man scoring",
        "postup": "Scoring on post-ups",
        "spotup": "Scoring on spot-ups",
        "handoff": "Scoring on handoffs",
        "cut": "Scoring on cuts",
        "offscreen": "Scoring off screens",
        "restricted_area": "Finishing at the rim",
        "paint": "Making paint shots (non-rim)",
        "mid_range": "Making mid-range shots",
        "corner_three": "Making corner threes",
        "above_break_three": "Making above-the-break threes",
        "offensive_rebounding": "Offensive rebounding",
        "turnovers": "Ball security",
        "free_throws": "Scoring at the free throw line",
    },
    "defense": {
        "isolation": "Defending isolations",
        "transition": "Defending in transition",
        "prballhandler": "Defending the P&R ball-handler",
        "prrollman": "Defending the P&R roll man",
        "postup": "Defending post-ups",
        "spotup": "Defending spot-ups",
        "handoff": "Defending handoffs",
        "cut": "Defending cuts",
        "offscreen": "Defending off-screen plays",
        "restricted_area": "Defending the rim",
        "paint": "Defending paint shots (non-rim)",
        "mid_range": "Defending mid-range shots",
        "corner_three": "Defending corner threes",
        "above_break_three": "Defending above-the-break threes",
        "offensive_rebounding": "Limiting offensive rebounds",
        "turnovers": "Forcing turnovers",
        "free_throws": "Limiting free throws",
    },
}

# How each measured number reads, by (side, skill group) or, for the factors,
# (side, skill). Defense numbers are what opponents did against the team.
MEASURES = {
    ("offense", "play_type"): "{v:.2f} points per play",
    ("defense", "play_type"): "allow {v:.2f} points per play",
    ("offense", "zone"): "make {v:.1f}%",
    ("defense", "zone"): "opponents make {v:.1f}%",
    ("offense", "offensive_rebounding"): "rebound {v:.1f}% of their own misses",
    ("defense", "offensive_rebounding"): "opponents rebound {v:.1f}% of their misses",
    ("offense", "turnovers"): "{v:.1f} turnovers per 100 plays",
    ("defense", "turnovers"): "force {v:.1f} turnovers per 100 plays",
    ("offense", "free_throws"): "{v:.1f} free throws made per 100 shots",
    ("defense", "free_throws"): "allow {v:.1f} free throws per 100 shots",
}


def side_name(side: str, skill: str) -> str:
    return SIDE_NAMES[side].get(skill, SKILL_NAMES.get(skill, skill))


def league_efficiency(style: pd.DataFrame) -> dict[tuple[str, str], float]:
    """The league's efficiency per (side, skill) for one season's style
    frame: weighted by possessions or attempts where a skill has them, as
    game_collisions does, and the plain team average for the factors."""
    out: dict[tuple[str, str], float] = {}
    for (side, skill), rows in style.dropna(subset=["efficiency"]).groupby(["side", "skill"]):
        volume = rows["volume"].fillna(0)
        out[(str(side), str(skill))] = float(
            (rows["efficiency"] * volume).sum() / volume.sum()
            if volume.sum() > 0
            else rows["efficiency"].mean()
        )
    return out


def measure_text(side: str, group: str, skill: str, value: float, league: float) -> str:
    """The number behind a strength or weakness, beside the league's:
    "allow 1.17 points per play (league 1.28)"."""
    form = MEASURES[(side, skill if group == "factor" else group)]
    decimals = 2 if group == "play_type" else 1
    unit = "%" if "%" in form else ""
    return f"{form.format(v=value)} (league {league:.{decimals}f}{unit})"


# Skills with player-level data for the personnel check, by direction.
PERSONNEL_SKILLS = {
    "their_offense": set(SKILL_NAMES) - {"turnovers"},
    "their_defense": {"turnovers"},
}


def label(team_pass: bool, n_capable: int | None) -> str:
    """The label for one opponent and one weakness. n_capable None means no
    player data exists for this skill and direction."""
    if n_capable is None:
        return TEAM_LEVEL if team_pass else NONE
    if team_pass:
        if n_capable == 0:
            # They do it often and well, but no single rotation player stands
            # out: the evidence is the team's, so the label says so.
            return TEAM_LEVEL
        return REAL if n_capable >= 2 else STAR
    return LATENT if n_capable >= 2 else NONE


def rotation(games: pd.DataFrame) -> pd.DataFrame:
    """Each team's rotation now: players averaging ROTATION_MPG+ minutes over
    the team's last ROTATION_GAMES games, whose latest game was for that team
    (so a traded player counts for his new team only).

    A game he missed while on the team counts as 0, but games before he first
    played for the team this season do not: a player who arrived 3 games ago
    is averaged over those 3 (minimum 1), so a recent trade-in isn't diluted.
    Players are keyed by player_id; the name is his latest spelling."""
    cols = ["team_id", "player_id", "player_name", "mpg_last10"]
    if games.empty:
        return pd.DataFrame(columns=cols)
    team_games = games[["team_id", "game_id", "game_date"]].drop_duplicates()
    team_games = (
        team_games.sort_values("game_date", kind="mergesort")
        .groupby("team_id")
        .tail(ROTATION_GAMES)
    )
    first = (
        games.groupby(["team_id", "player_id"])["game_date"]
        .min()
        .rename("first_date")
        .reset_index()
    )
    # One row per (team, player, window game on or after his first game).
    window = team_games.merge(first, on="team_id")
    window = window[window["game_date"] >= window["first_date"]]
    n_games = window.groupby(["team_id", "player_id"]).size().rename("n_games").reset_index()
    recent = games.merge(team_games[["team_id", "game_id"]], on=["team_id", "game_id"])
    mins = (
        recent.groupby(["team_id", "player_id"])["minutes_played"]
        .sum()
        .rename("minutes")
        .reset_index()
    )
    out = mins.merge(n_games, on=["team_id", "player_id"], how="left")
    out["n_games"] = out["n_games"].fillna(1).clip(lower=1)
    out["mpg_last10"] = out["minutes"] / out["n_games"]
    ordered = games.sort_values("game_date", kind="mergesort")
    latest = ordered.groupby("player_id").tail(1)[["player_id", "team_id", "player_name"]]
    out = out.merge(latest, on=["player_id", "team_id"])
    out = out[out["mpg_last10"] >= ROTATION_MPG]
    return out[cols].reset_index(drop=True)


def weaknesses(style: pd.DataFrame, team_id: int) -> pd.DataFrame:
    """The team's weaknesses in both directions, most exposed first:
    their_offense: a defensive skill at or below WEAKNESS_MAX (defensive
    turnovers are skipped: not forcing turnovers is a missed chance, not a
    weakness an opponent punishes);
    their_defense: an offensive play type or zone at or above RELIANCE_MIN
    frequency, and offensive turnovers at or below WEAKNESS_MAX.

    exposure (0-100, higher = more exposed) is 100 - our percentile for the
    efficiency weaknesses and our frequency percentile for reliances."""
    team = style[style["team_id"] == team_id]
    out = []
    r: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for r in team.itertuples():
        if r.side == "defense" and r.skill != "turnovers" and r.efficiency_pctile <= WEAKNESS_MAX:
            out.append(
                {
                    "direction": "their_offense",
                    "skill_group": r.skill_group,
                    "skill": r.skill,
                    "our_side": "defense",
                    "their_side": "offense",
                    "our_pctile": r.efficiency_pctile,
                    "our_value": r.efficiency,
                    "exposure": 100 - r.efficiency_pctile,
                }
            )
        elif (
            r.side == "offense"
            and r.skill_group in ("play_type", "zone")
            and r.frequency_pctile >= RELIANCE_MIN
        ):
            out.append(
                {
                    "direction": "their_defense",
                    "skill_group": r.skill_group,
                    "skill": r.skill,
                    "our_side": "offense",
                    "their_side": "defense",
                    "our_pctile": r.frequency_pctile,
                    "our_value": r.frequency,
                    "exposure": r.frequency_pctile,
                }
            )
        elif r.side == "offense" and r.skill == "turnovers" and r.efficiency_pctile <= WEAKNESS_MAX:
            out.append(
                {
                    "direction": "their_defense",
                    "skill_group": r.skill_group,
                    "skill": r.skill,
                    "our_side": "offense",
                    "their_side": "defense",
                    "our_pctile": r.efficiency_pctile,
                    "our_value": r.efficiency,
                    "exposure": 100 - r.efficiency_pctile,
                }
            )
    cols = [
        "direction",
        "skill_group",
        "skill",
        "our_side",
        "their_side",
        "our_pctile",
        "our_value",
        "exposure",
    ]
    return (
        pd.DataFrame(out, columns=cols)
        .sort_values("exposure", ascending=False, kind="mergesort")
        .reset_index(drop=True)
    )


def _team_pass(direction: str, freq: float, eff: float) -> bool:
    if direction == "their_offense":
        return freq >= TEAM_FREQ_MIN and eff >= TEAM_EFF_MIN
    return eff >= DEFENSE_STRENGTH_MIN


def punishers(
    style: pd.DataFrame,
    skills: pd.DataFrame,
    rot: pd.DataFrame,
    team_id: int,
    weakness: pd.Series,
) -> pd.DataFrame:
    """Every other team, labelled for one weakness, most dangerous first.
    mismatch = their percentile at the skill plus how exposed we are, minus
    100: for a defensive weakness that is their percentile minus ours; for a
    reliance or turnovers it is their defense's percentile minus how
    protected we are."""
    them = style[
        (style["team_id"] != team_id)
        & (style["side"] == weakness["their_side"])
        & (style["skill"] == weakness["skill"])
    ]
    has_personnel = weakness["skill"] in PERSONNEL_SKILLS[weakness["direction"]]
    capable_pool = skills[
        (skills["skill"] == weakness["skill"])
        & skills["sample_ok"].fillna(False).astype(bool)
        & (skills["efficiency_pctile"] >= CAPABLE_MIN)
    ]
    rows = []
    r: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for r in them.itertuples():
        team_pass = _team_pass(weakness["direction"], r.frequency_pctile, r.efficiency_pctile)
        if has_personnel:
            rot_ids = set(rot.loc[rot["team_id"] == r.team_id, "player_id"])
            cap = capable_pool[
                (capable_pool["team_id"] == r.team_id) & capable_pool["player_id"].isin(rot_ids)
            ]
            cap = cap.sort_values("efficiency_pctile", ascending=False)
            names = cap["player_name"].drop_duplicates().tolist()
            lab = label(team_pass, len(names))
        else:
            names = []
            lab = label(team_pass, None)
        rows.append(
            {
                "team_id": r.team_id,
                "team_abbreviation": r.team_abbreviation,
                "label": lab,
                "mismatch": round(r.efficiency_pctile + weakness["exposure"] - 100, 1),
                "their_freq_pctile": r.frequency_pctile,
                "their_eff_pctile": r.efficiency_pctile,
                "capable": names,
            }
        )
    order = {REAL: 0, STAR: 1, TEAM_LEVEL: 2, LATENT: 3, NONE: 4}
    out = pd.DataFrame(
        rows,
        columns=[
            "team_id",
            "team_abbreviation",
            "label",
            "mismatch",
            "their_freq_pctile",
            "their_eff_pctile",
            "capable",
        ],
    )
    out["_o"] = out["label"].map(order)
    return (
        out.sort_values(["_o", "mismatch"], ascending=[True, False])
        .drop(columns="_o")
        .reset_index(drop=True)
    )


def strengths(style: pd.DataFrame, team_id: int, side: str, n: int = 5) -> pd.DataFrame:
    """The team's best skills on one side by efficiency percentile. On offense
    a play type or zone also needs at least league-median frequency, so a rare
    play the team happens to score on doesn't count as a strength."""
    team = style[(style["team_id"] == team_id) & (style["side"] == side)]
    if side == "offense":
        team = team[(team["skill_group"] == "factor") | (team["frequency_pctile"] >= 50)]
    return team.sort_values("efficiency_pctile", ascending=False).head(n).reset_index(drop=True)


def carriers(
    skills: pd.DataFrame, rot: pd.DataFrame, team_id: int, n: int = 2
) -> dict[str, list[str]]:
    """For each play type, the team's top `n` rotation players by possessions
    for this team."""
    rot_ids = set(rot.loc[rot["team_id"] == team_id, "player_id"])
    pt = skills[
        (skills["team_id"] == team_id)
        & (skills["skill_group"] == "play_type")
        & skills["player_id"].isin(rot_ids)
    ]
    out: dict[str, list[str]] = {}
    for skill, grp in pt.groupby("skill"):
        out[str(skill)] = (
            grp.sort_values("volume_team", ascending=False)["player_name"].head(n).tolist()
        )
    return out


def is_early_season(team_games: int) -> bool:
    return team_games < EARLY_SEASON_GAMES


def league_rank(pctile: float, n_teams: int) -> int:
    """The league rank (1 = best) behind a percentile from mart_team_style,
    which is 100 * (1 - (rank - 1) / (n - 1)), so this is exact for a team."""
    return 1 + round((100 - pctile) / 100 * (n_teams - 1))


def flag_sentence(lab: str, team: str, skill: str, has_players: bool = True) -> str:
    """One likelihood sentence per label. Never 'will'. has_players False means
    there is no player data for the row (their defense against a play type or
    zone), so the team-level sentence cannot say no player stands out."""
    if skill == "turnovers":
        return {
            REAL: f"{team} is likely to pressure the ball and force turnovers, across the rotation.",
            STAR: f"{team} is likely to force turnovers, mostly through one player.",
            TEAM_LEVEL: f"{team} is likely to force turnovers as a team, "
            "with no single player standing out.",
            LATENT: f"{team} doesn't force many turnovers as a team, but has players who can.",
            NONE: f"{team} is unlikely to force many turnovers.",
        }[lab]
    name = SKILL_NAMES.get(skill, skill)
    if not has_players and lab == TEAM_LEVEL:
        return f"{team} is likely to take {name} away as a team defense."
    return {
        REAL: f"{team} is a likely threat here: {name} is how they play.",
        STAR: f"{team} is a likely threat through one player on {name}.",
        LATENT: f"{team} doesn't do {name} often and well as a team, but has the players for it.",
        TEAM_LEVEL: f"{team} is likely to cause problems on {name} as a team, "
        "with no single player standing out.",
        NONE: f"{team} is unlikely to punish {name}.",
    }[lab]


COLLISION_COLUMNS = [
    "skill",
    "their_poss_pg",
    "their_ppp",
    "league_off_ppp",
    "our_allowed",
    "league_def_ppp",
    "their_games",
    "our_games",
]


def game_collisions(style: pd.DataFrame, us_id: int, them_id: int) -> pd.DataFrame:
    """The play types on which an opponent's offense lines up against our
    defense, from observed season numbers only (one season's style frame).

    A play type is flagged when all three hold:
      1. they run it at least COLLISION_MIN_POSS_PG times a game
         (season possessions / games played);
      2. their points per possession on it are at least the league's;
      3. we allow at least COLLISION_LEAK_MIN more points per possession on it
         than the league does.
    League averages are possession-weighted across every team:
    sum(volume * efficiency) / sum(volume), per side and play type.

    Sorted by their possessions a game, most first. Empty (same columns) when
    nothing lines up."""
    empty = pd.DataFrame(columns=COLLISION_COLUMNS)
    needed = {"team_id", "side", "skill_group", "skill", "efficiency", "volume", "games"}
    if style.empty or not needed <= set(style.columns):
        return empty
    pt = style[(style["skill_group"] == "play_type")].dropna(
        subset=["volume", "games", "efficiency"]
    )
    pt = pt[pt["volume"] > 0].assign(points=lambda d: d["volume"] * d["efficiency"])
    league = pt.groupby(["side", "skill"])[["points", "volume"]].sum()
    league_ppp = league["points"] / league["volume"]
    theirs = pt[(pt["team_id"] == them_id) & (pt["side"] == "offense")].set_index("skill")
    ours = pt[(pt["team_id"] == us_id) & (pt["side"] == "defense")].set_index("skill")
    rows = []
    for skill in theirs.index.intersection(ours.index):
        t, o = theirs.loc[skill], ours.loc[skill]
        if t["games"] <= 0:
            continue
        poss_pg = float(t["volume"] / t["games"])
        league_off = float(league_ppp[("offense", skill)])
        league_def = float(league_ppp[("defense", skill)])
        if (
            poss_pg >= COLLISION_MIN_POSS_PG
            and t["efficiency"] >= league_off
            and o["efficiency"] >= league_def + COLLISION_LEAK_MIN
        ):
            rows.append(
                {
                    "skill": str(skill),
                    "their_poss_pg": poss_pg,
                    "their_ppp": float(t["efficiency"]),
                    "league_off_ppp": league_off,
                    "our_allowed": float(o["efficiency"]),
                    "league_def_ppp": league_def,
                    "their_games": int(t["games"]),
                    "our_games": int(o["games"]),
                }
            )
    if not rows:
        return empty
    return (
        pd.DataFrame(rows, columns=COLLISION_COLUMNS)
        .sort_values("their_poss_pg", ascending=False, kind="mergesort")
        .reset_index(drop=True)
    )


SLATE_COLUMNS = ["game_id", "attacker", "defender", *COLLISION_COLUMNS]


def slate_flags(style: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Every flagged play type in a set of games, both ways round: the away
    offense on the home defense, then the home offense on the away defense.
    games needs game_id, home, away, home_id and away_id; a game whose team
    has no style rows (or no id yet) is skipped. Same rule as
    game_collisions."""
    out = []
    g: Any  # itertuples() rows: pandas-stubs types each field as any scalar
    for g in games.itertuples():
        if pd.isna(g.home_id) or pd.isna(g.away_id):
            continue
        sides = (
            (str(g.away), str(g.home), int(g.away_id), int(g.home_id)),
            (str(g.home), str(g.away), int(g.home_id), int(g.away_id)),
        )
        for attacker, defender, att_id, def_id in sides:
            hits = game_collisions(style, def_id, att_id)
            if hits.empty:
                continue
            out.append(hits.assign(game_id=g.game_id, attacker=attacker, defender=defender))
    if not out:
        return pd.DataFrame(columns=SLATE_COLUMNS)
    return pd.concat(out, ignore_index=True)[SLATE_COLUMNS]


def slate_line(r: Any) -> str:
    """One flag in a day's list, with the numbers that decided it."""
    return (
        f"{r.attacker} {SKILL_NAMES.get(r.skill, r.skill)}: {r.their_poss_pg:.1f} a game at "
        f"{r.their_ppp:.2f} points per possession (league {r.league_off_ppp:.2f}) · "
        f"{r.defender} allow {r.our_allowed:.2f} (league {r.league_def_ppp:.2f})"
    )


def threat_summary(shown: pd.DataFrame, latent_names: int = 0) -> str:
    """The teams that can punish one weakness, grouped by label in the
    punishers() order, e.g. 'Real threat: DEN, OKC · Star-dependent: MEM'.
    Latent teams are counted rather than named unless latent_names allows
    that many names. Empty frame -> 'None right now'."""
    if shown.empty:
        return "None right now"
    parts = []
    for lab in (REAL, STAR, TEAM_LEVEL, LATENT):
        names = shown.loc[shown["label"] == lab, "team_abbreviation"].astype(str).tolist()
        if not names:
            continue
        if lab == LATENT and len(names) > latent_names:
            parts.append(f"{lab}: {len(names)} team{'s' if len(names) != 1 else ''}")
        else:
            parts.append(f"{lab}: {', '.join(names)}")
    return " · ".join(parts)
