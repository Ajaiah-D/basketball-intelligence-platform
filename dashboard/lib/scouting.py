"""Team scouting logic: a team's weaknesses, who can punish them, and the
labels the Scouting tab prints. Pure pandas, no Streamlit, no SQL: the data
module reads mart_team_style, mart_player_skill and the player games, and
this module only reasons over those frames.

The idea: every weakness has a strength that exploits it, and a threat needs
both. Two directions:
  their_offense  our defense allows a lot on a skill, and they do it often and well
  their_defense  we lean on a skill on offense, and their defense takes it away
                 (or we turn it over and they force turnovers)

A threat passes two checks. The team check: they do it often and well. The
personnel check: their current rotation has players capable at it. Labels:
  Real threat        team check passes, 2+ capable rotation players
  Star-dependent     team check passes, 0-1 capable
  Latent             team check fails, 2+ capable
  No threat          otherwise
  Team-level threat  team check passes where no player data exists (the
                     their_defense direction for play types and zones)

Every threshold below is a starting value the backtest will tune.
"""

from __future__ import annotations

import pandas as pd

WEAKNESS_MAX = 35.0         # defensive efficiency percentile at or below: a weakness
RELIANCE_MIN = 65.0         # offensive frequency percentile at or above: a reliance
TEAM_FREQ_MIN = 60.0        # team check: they do it often
TEAM_EFF_MIN = 50.0         # team check: and at least league-average well
DEFENSE_STRENGTH_MIN = 65.0  # their defense takes a skill away
ROTATION_MPG = 15.0
ROTATION_GAMES = 10
CAPABLE_MIN = 60.0
EARLY_SEASON_GAMES = 15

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
    the team's last ROTATION_GAMES games (a game he missed counts as 0), whose
    latest game was for that team (so a traded player counts for his new team
    only)."""
    if games.empty:
        return pd.DataFrame(columns=["team_id", "player_id", "player_name", "mpg_last10"])
    team_games = games[["team_id", "game_id", "game_date"]].drop_duplicates()
    team_games = team_games.sort_values("game_date").groupby("team_id").tail(ROTATION_GAMES)
    recent = games.merge(team_games[["team_id", "game_id"]], on=["team_id", "game_id"])
    n_games = team_games.groupby("team_id").size().rename("n_games")
    mins = recent.groupby(["team_id", "player_id", "player_name"])["minutes_played"].sum()
    out = mins.reset_index().merge(n_games, on="team_id")
    out["mpg_last10"] = out["minutes_played"] / out["n_games"]
    latest = games.sort_values("game_date").groupby("player_id").tail(1)[["player_id", "team_id"]]
    out = out.merge(latest, on=["player_id", "team_id"])
    out = out[out["mpg_last10"] >= ROTATION_MPG]
    return out[["team_id", "player_id", "player_name", "mpg_last10"]].reset_index(drop=True)


def weaknesses(style: pd.DataFrame, team_id: int) -> pd.DataFrame:
    """The team's weaknesses in both directions:
    their_offense: a defensive skill at or below WEAKNESS_MAX;
    their_defense: an offensive play type or zone at or above RELIANCE_MIN
    frequency, and offensive turnovers at or below WEAKNESS_MAX."""
    team = style[style["team_id"] == team_id]
    out = []
    for r in team.itertuples():
        if r.side == "defense" and r.efficiency_pctile <= WEAKNESS_MAX:
            out.append(dict(direction="their_offense", skill_group=r.skill_group, skill=r.skill,
                            our_side="defense", their_side="offense",
                            our_pctile=r.efficiency_pctile, our_value=r.efficiency))
        elif r.side == "offense" and r.skill_group in ("play_type", "zone") \
                and r.frequency_pctile >= RELIANCE_MIN:
            out.append(dict(direction="their_defense", skill_group=r.skill_group, skill=r.skill,
                            our_side="offense", their_side="defense",
                            our_pctile=r.frequency_pctile, our_value=r.frequency))
        elif r.side == "offense" and r.skill == "turnovers" and r.efficiency_pctile <= WEAKNESS_MAX:
            out.append(dict(direction="their_defense", skill_group=r.skill_group, skill=r.skill,
                            our_side="offense", their_side="defense",
                            our_pctile=r.efficiency_pctile, our_value=r.efficiency))
    cols = ["direction", "skill_group", "skill", "our_side", "their_side", "our_pctile", "our_value"]
    return pd.DataFrame(out, columns=cols).sort_values("our_pctile").reset_index(drop=True)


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
    mismatch = their percentile at the skill minus ours at it."""
    them = style[
        (style["team_id"] != team_id)
        & (style["side"] == weakness["their_side"])
        & (style["skill"] == weakness["skill"])
    ]
    has_personnel = weakness["skill"] in PERSONNEL_SKILLS[weakness["direction"]]
    capable_pool = skills[
        (skills["skill"] == weakness["skill"])
        & skills["sample_ok"].astype(bool)
        & (skills["efficiency_pctile"] >= CAPABLE_MIN)
    ]
    rows = []
    for r in them.itertuples():
        team_pass = _team_pass(weakness["direction"], r.frequency_pctile, r.efficiency_pctile)
        if has_personnel:
            rot_ids = set(rot.loc[rot["team_id"] == r.team_id, "player_id"])
            cap = capable_pool[(capable_pool["team_id"] == r.team_id)
                               & capable_pool["player_id"].isin(rot_ids)]
            cap = cap.sort_values("efficiency_pctile", ascending=False)
            names = cap["player_name"].drop_duplicates().tolist()
            lab = label(team_pass, len(names))
        else:
            names = []
            lab = label(team_pass, None)
        rows.append(dict(team_id=r.team_id, team_abbreviation=r.team_abbreviation, label=lab,
                         mismatch=round(r.efficiency_pctile - weakness["our_pctile"], 1)
                         if weakness["direction"] == "their_offense"
                         else round(r.efficiency_pctile - (100 - weakness["our_pctile"]), 1),
                         their_freq_pctile=r.frequency_pctile,
                         their_eff_pctile=r.efficiency_pctile, capable=names))
    order = {REAL: 0, STAR: 1, TEAM_LEVEL: 2, LATENT: 3, NONE: 4}
    out = pd.DataFrame(rows, columns=["team_id", "team_abbreviation", "label", "mismatch",
                                      "their_freq_pctile", "their_eff_pctile", "capable"])
    out["_o"] = out["label"].map(order)
    return out.sort_values(["_o", "mismatch"], ascending=[True, False]).drop(columns="_o") \
              .reset_index(drop=True)


def strengths(style: pd.DataFrame, team_id: int, side: str, n: int = 5) -> pd.DataFrame:
    """The team's best skills on one side by efficiency percentile. On offense
    a play type or zone also needs at least league-median frequency, so a rare
    play the team happens to score on doesn't count as a strength."""
    team = style[(style["team_id"] == team_id) & (style["side"] == side)]
    if side == "offense":
        team = team[(team["skill_group"] == "factor") | (team["frequency_pctile"] >= 50)]
    return team.sort_values("efficiency_pctile", ascending=False).head(n).reset_index(drop=True)


def carriers(skills: pd.DataFrame, rot: pd.DataFrame, team_id: int, n: int = 2) -> dict[str, list[str]]:
    """For each play type, the team's top `n` rotation players by possessions
    for this team."""
    rot_ids = set(rot.loc[rot["team_id"] == team_id, "player_id"])
    pt = skills[(skills["team_id"] == team_id) & (skills["skill_group"] == "play_type")
                & skills["player_id"].isin(rot_ids)]
    out: dict[str, list[str]] = {}
    for skill, grp in pt.groupby("skill"):
        out[str(skill)] = grp.sort_values("volume_team", ascending=False)["player_name"].head(n).tolist()
    return out


def is_early_season(team_games: int) -> bool:
    return team_games < EARLY_SEASON_GAMES


def flag_sentence(lab: str, team: str, skill: str) -> str:
    """One likelihood sentence per label. Never 'will'."""
    name = SKILL_NAMES.get(skill, skill)
    return {
        REAL: f"{team} is a likely threat here: {name.lower()} is how they play.",
        STAR: f"{team} is a likely threat through one player on {name.lower()}.",
        LATENT: f"{team} rarely uses {name.lower()}, but has the players to switch to it.",
        TEAM_LEVEL: f"{team} is likely to cause problems on {name.lower()} as a team, "
                    "with no single player standing out.",
        NONE: f"{team} is unlikely to punish {name.lower()}.",
    }[lab]
