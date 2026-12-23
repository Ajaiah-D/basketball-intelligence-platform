"""Plain-English explanations for every stat a casual fan might not know.

One place, so "usage" means the same thing on the Overview, Players and
Teams pages. Two ways onto the page:

  - theme.tip(TERMS[...]) - a hoverable/tappable ⓘ next to a card title,
    KPI label or HTML table header.
  - marked(label) / described(label) - st.column_config kwargs for the
    canvas-drawn data grids, which can't hold an HTML icon: `marked` puts
    "ⓘ" in the header text for real jargon (TS%, USG%...), `described`
    adds the hover text only, for abbreviations most fans can read (FGA).
"""

from __future__ import annotations

MARK = "ⓘ"

_TS = (
    "True shooting %: scoring efficiency that counts 3-pointers as worth more "
    "and includes free throws. League average is usually around 56-58%."
)
_USG = (
    "Usage rate: the share of his team's plays a player finishes - with a shot, "
    "free throws or a turnover - while he's on the court. About 20% is average; "
    "30%+ means the offense runs through him."
)
_REB = (
    "Rebound rate: the share of available rebounds he grabbed while on the "
    "court. Fairer than rebounds per game, which rewards players who simply "
    "play more minutes."
)
_GMSC = (
    "Game score: a one-number summary of a box score (John Hollinger's "
    "formula), scaled like points. Qualified players usually average around "
    "8-9 a game over a season."
)
_PIE = (
    "Player Impact Estimate: the NBA's own measure of a player's share of "
    "everything that happened in his games. About 10 is average."
)
_PLUS_MINUS = (
    "Plus/minus: how many points his team outscored opponents by while "
    "he was on the court. It depends heavily on teammates."
)

_FOULS = (
    "Personal fouls per 36 minutes on the court. Fouling partly reflects role: "
    "rim protectors challenge more shots and foul more, so a center's high count "
    "(a short bar where fewer fouls rank higher) can reflect his job rather than "
    "his defense."
)

TERMS = {
    # Box score abbreviations
    "GP": "Games played.",
    "MIN": "Minutes played per game.",
    "PTS": "Points scored.",
    "REB": "Rebounds: missed shots he grabbed, at either end of the floor.",
    "AST": "Assists: passes that led straight to a teammate's basket.",
    "FG%": "Field goal percentage: the share of shots made, free throws not included.",
    "FGA": "Field goal attempts per game - shots taken, 2s and 3s together.",
    "STL": "Steals per game: times he took the ball away from an opponent.",
    "BLK": "Blocks per game: opponents' shots he swatted away.",
    "3PM": "Three-pointers made per game.",
    "3PA": "Three-point attempts per game.",
    "Minutes (game)": "Minutes played in this game.",
    "3PM (game)": "Three-pointers made in this game.",
    "3P%": "Three-point percentage: the share of three-point shots made.",
    "FT%": "Free throw percentage: the share of free throws made.",
    "FTA": "Free throw attempts per game.",
    "+/-": _PLUS_MINUS,
    # Advanced player metrics
    "TS%": _TS,
    "eFG%": (
        "Effective field goal %: field goal percentage with each 3-pointer "
        "counted as 1.5 makes, since it's worth 50% more."
    ),
    "USG%": _USG,
    "AST%": "Assist rate: the share of teammates' baskets he assisted while on the court.",
    "REB%": _REB,
    "TOV%": "Turnover rate: turnovers per 100 plays he finished. Lower is better.",
    "STL%": (
        "Steal rate: the share of opponent possessions that ended in his steal "
        "while he was on the court."
    ),
    "BLK%": ("Block rate: the share of opponents' 2-point shots he blocked while on the court."),
    "ORB%": (
        "Offensive rebound rate: the share of his team's missed shots he "
        "rebounded while on the court."
    ),
    "DRB%": (
        "Defensive rebound rate: the share of opponents' missed shots he "
        "rebounded while on the court."
    ),
    "FT rate (player)": (
        "Free throw rate: his free throw attempts per field goal attempt - how "
        "often he gets to the line for each shot he takes."
    ),
    "3PA rate (player)": (
        "Three-point attempt rate: the share of his field goal attempts that are three-pointers."
    ),
    "3PA share": (
        "His share of the team's three-point attempts that season, out of every "
        "player who took one for it."
    ),
    "PF/36": _FOULS,
    "Def. on/off": (
        "The team's defensive rating (points allowed per 100 possessions) with "
        "him on the court, minus an estimate with him off: (team - s × on) / "
        "(1 - s), where s is his share of the team's minutes. Below 0, the team "
        "allowed fewer points with him on. Only for 500+ minutes with one team, "
        "from 1996-97, when the NBA's on-court ratings begin."
    ),
    # Defense (mart_player_defense), the Player tab's Defense section and the
    # All players table's Defense set
    "Age": (
        "His age that season: the NBA's own figure from 1996-97, otherwise his "
        "age on February 1 of the season from his birthdate."
    ),
    "STL/36": "Steals per 36 minutes on the court.",
    "BLK/36": "Blocks per 36 minutes on the court.",
    "Fouls/36": _FOULS,
    "Def rating": (
        "Defensive rating: points his team allowed per 100 possessions while he "
        "was on the court (NBA figure, from 1996-97). Lower is better, but it "
        "depends a lot on his teammates."
    ),
    "Opp FG% vs normal": (
        "How opponents shot with him as the closest defender, minus how those "
        "same shooters usually shoot. -3 means they made 3 points' worth of "
        "percentage less than normal. Lower is better. NBA player tracking, "
        "from 2013-14."
    ),
    "Rim FG% allowed": (
        "Opponents' field goal % on shots within 6 feet when he was the closest "
        "defender. Lower is better. From 2013-14."
    ),
    "Rim FGA": "Shots within 6 feet he defended as the closest defender over the season.",
    "Deflections/36": (
        "Passes or dribbles he got a hand on, per 36 minutes. NBA hustle tracking, from 2016-17."
    ),
    "Contested/36": "Shots he contested per 36 minutes (hustle tracking, from 2016-17).",
    "Charges/36": "Offensive fouls he drew by taking a charge, per 36 minutes (from 2016-17).",
    "Loose balls/36": "Loose balls he recovered on defense, per 36 minutes (from 2016-17).",
    "Box-outs/36": "Times he boxed out on a defensive rebound, per 36 minutes (from 2016-17).",
    "On/off": (
        "The team's defensive rating with him on the court minus with him off. "
        "Below 0, the team allowed fewer points with him on. Lower is better. "
        "From 500 minutes. The NBA's lineup numbers from 2007-08, a traded "
        "player's teams weighted by his minutes on each; from 1996-97 to "
        "2006-07 an estimate, only for players with one team all season."
    ),
    # Fouls drawn (mart_player_scoring), the Players scatter and the Similar
    # players tab's Scoring style view
    "Fouls drawn/36": (
        "Personal fouls opponents committed on him per 36 minutes, shooting "
        "fouls and the rest: how often he draws contact. NBA figure, from 2005-06."
    ),
    # The Similar players tab's views: shares of his shots, of his
    # possessions and of the shots he defended
    "Rim %": (
        "The share of his shots taken in the restricted area, the half-circle "
        "under the basket (NBA shot locations, from 1996-97)."
    ),
    "Mid %": "The share of his shots that were mid-range twos, outside the paint.",
    "Corner 3 %": "The share of his shots that were corner threes, the shortest three.",
    "Above-break 3 %": "The share of his shots that were threes from above the break.",
    "3PA/36": "Three-point attempts per 36 minutes on the court.",
    "Iso %": (
        "The share of his possessions that were isolations: one-on-one with no "
        "screen (Synergy play types, from 2015-16)."
    ),
    "PnR handler %": (
        "The share of his possessions finished as the pick-and-roll ball "
        "handler (Synergy, from 2015-16)."
    ),
    "Roll man %": (
        "The share of his possessions finished as the screener in a "
        "pick-and-roll, rolling or popping (Synergy, from 2015-16)."
    ),
    "Post-up %": (
        "The share of his possessions finished from a post-up, back to the "
        "basket (Synergy, from 2015-16)."
    ),
    "Spot-up %": (
        "The share of his possessions finished catching and shooting or "
        "attacking off a pass (Synergy, from 2015-16)."
    ),
    "Rim share (def)": (
        "Of the shots he defended as the closest defender, the share that came "
        "within 6 feet of the basket: how much of his defense is at the rim. "
        "NBA player tracking, from 2013-14."
    ),
    "Screen assists/36": (
        "Screens he set that led straight to a teammate's basket, per 36 minutes "
        "(hustle tracking, from 2016-17)."
    ),
    "Height": "His listed height.",
    "GmSc": _GMSC,
    "P/36": "Points per 36 minutes: his scoring rate if he played a starter's minutes.",
    "P/100": "Points per 100 possessions: his scoring rate with team pace taken out.",
    "NET": (
        "Net rating: points his team scored minus points it allowed per 100 "
        "possessions while he was on the court."
    ),
    "PIE": _PIE,
    # Leader-card titles - same meaning, readable names
    "True shooting": _TS,
    "Usage": _USG,
    "Game score": _GMSC,
    "AST/TO": (
        "Assist-to-turnover ratio: assists per turnover. Players averaging 5+ "
        "assists usually sit around 2.5."
    ),
    # Team metrics
    "PCT": "Winning percentage: wins divided by games played.",
    "OPP": "Points allowed per game.",
    "Team +/-": "Average point margin: points scored minus points allowed, per game.",
    "Form": "The last five games, oldest to newest. Green is a win, red a loss.",
    "Net / game": "Average point margin: points scored minus points allowed, per game.",
    "Offensive rating": (
        "Points scored per 100 possessions. Taking pace out lets a "
        "fast team and a slow one compare fairly."
    ),
    "Defensive rating": "Points allowed per 100 possessions. Lower is better.",
    "Net rating": (
        "Offensive rating minus defensive rating: how many points per 100 "
        "possessions a team outscores opponents by."
    ),
    "Pace": "Possessions per 48 minutes - how fast a team plays.",
    "Close games": (
        "The share of games decided by 5 points or fewer - how competitive the season has been."
    ),
    "Four Factors": (
        "Dean Oliver's four things that decide most games: shooting, "
        "turnovers, rebounding and free throws. Each is measured on "
        "offense and again on defense (what opponents managed)."
    ),
    "Shooting": (
        "Effective FG% - field goal percentage with 3-pointers counted as "
        "1.5 makes. Offense: higher is better. Defense: what opponents shot; "
        "lower is better."
    ),
    "Turnovers": (
        "Turnovers per 100 plays. Offense: lower is better. Defense: how "
        "many the team forced from opponents; higher is better."
    ),
    "Rebounding": (
        "Offense: the share of its own misses a team rebounds. Defense: "
        "the share of opponents' misses it rebounds. Higher is better on "
        "both."
    ),
    "Free throws": (
        "Free throws made per field goal attempt - how often a team gets "
        "to the line and scores. Offense: higher is better. Defense: lower "
        "is better, it means fouling less."
    ),
    # The team profile chart (league ranks on every key stat)
    "League ranks": (
        "Each bar's length is where the team ranks among that season's "
        "teams, as a percentile: 100 is first in the league, 0 last, and the "
        "dashed line is the league median. For each stat, rank 1 is the end "
        "that usually helps a team: the most points per 100, the fewest "
        "turnovers, the fewest points allowed. Pace and 3-pt rate are style, "
        "shown in gray, ranked from the fastest and the most threes taken."
    ),
    "Player percentile": (
        "Where a player-season ranks among that season's qualified players "
        "(those with enough games to be ranked: 60% of the most anyone "
        "played, between 1 and 25): 100 is the top of the season, 50 the "
        "middle. Turnover rate is ranked the other way, so fewer turnovers "
        "is a higher percentile."
    ),
    "Compare two stats": (
        "Each dot is a team that season, on the two stats you pick. The "
        "dashed lines mark the league average of each. Where lower numbers "
        "help a team (points allowed, turnovers), the axis is reversed so up "
        "and right always lead toward first in the league."
    ),
    "3-pt rate": (
        "Three-point attempt rate: the share of a team's shots taken from "
        "three. A style choice, ranked from the most threes taken."
    ),
    "Turnover rate": "Turnovers per 100 plays a team finished. Lower is better.",
    "Off. rebound %": "The share of its own missed shots a team rebounds.",
    "FT rate": (
        "Free throw rate: free throws made per field goal attempt - how often "
        "a team gets to the line and scores."
    ),
    "Assist rate": "The share of a team's baskets that came from an assist.",
    "Opp eFG%": "The effective FG% opponents shot against the team. Lower is better.",
    "Opp 3P%": "The three-point percentage opponents shot against the team. Lower is better.",
    "Opp turnover rate": (
        "Turnovers the team forced: opponents' turnovers per 100 of their plays. Higher is better."
    ),
    "Def. rebound %": "The share of opponents' missed shots a team rebounds.",
    "Opp FT rate": (
        "Free throws opponents made per field goal attempt - how often the "
        "team fouls them into points. Lower is better."
    ),
    "Seed": "Where the team sits in its conference standings.",
    "Close-game record": "Wins and losses in games decided by 5 points or fewer.",
    "Vs winning teams": "Record against teams that finished the season above .500.",
    # The player breakdown under the profile
    "Player breakdown": (
        "Each dot is one rotation player (10+ games for this team, fewer early "
        "in a season), sized by his minutes for it. The dashed line is the "
        "league median among qualified players that season."
    ),
    # Predictions
    "Accuracy": "The share of games where the predicted winner actually won.",
    "Brier score": (
        "How well-calibrated the win probabilities were: 0 is perfect, "
        "0.25 is what always guessing 50/50 would score. Lower is better."
    ),
    "Margin error": (
        "How many points the predicted margin missed the real final margin by, on average."
    ),
    "Win probability": (
        "The model's chance that the home team wins, from 0% to 100%. "
        "60% means that in 10 games like this one, the home team "
        "would be expected to win about 6."
    ),
    "Predicted margin": (
        "How many points the model expects the favorite to win by. "
        "It is a best guess, and real margins swing widely around it."
    ),
    "Chance": (
        "The model's chance that its pick wins. The bar runs from 50%, a "
        "coin flip, to 100%. Under 55% the game reads as a toss-up and "
        "neither team is marked."
    ),
    "Pick": (
        "The team the model gave the better chance of winning, from its "
        "first prediction for the game. A 50% call counts as a home pick."
    ),
    "Final": "The winning team and the final score.",
    "Correct": "✓ when the model's pick won the game, ✗ when it lost.",
    "Calibration": (
        "Whether the percentages can be trusted. Games are grouped by the "
        "chance the model gave the home team; if it is well calibrated, "
        "teams given 70% win about 70% of those games, and the dots sit "
        "on the dashed line."
    ),
    # Schedule
    "Top scorer": (
        "The player who scored the most points in the game. A tie goes to "
        "the name that sorts first."
    ),
    "Model pick": (
        "The team the model gives the better chance of winning, in bold in "
        "its team colour, with that chance. Under 55% neither team is "
        "marked and the game reads as a toss-up."
    ),
    "Result": "W or L, then the score with this team's points first.",
    "Record": "Wins and losses after each game, counting finished games only.",
    # Arcade team builder
    "Impact": (
        "The team builder's rating of one player-season: about how many points "
        "of margin he adds per 36 minutes, read from his box-score rates "
        "compared with that season's league, so eras compare fairly. 0 is a "
        "typical rotation player, +2 is star level and the best seasons ever "
        "reach about +5 to +6."
    ),
    "Team rating": (
        "Your eight-man team's net rating, in points per 100 "
        "possessions against an average NBA team: 0 is a .500 team, +10 "
        "is one of the best ever, and stacked rosters past that level off "
        "at about +16."
    ),
    "Projected record": (
        "The median record over 1,000 simulated 82-game seasons: half "
        "the simulations went better, half worse. The same team always "
        "gets the same projection."
    ),
    "Win range": (
        "The middle 80% of the 1,000 simulated seasons: one in ten went "
        "worse than the low end and one in ten better than the high end."
    ),
    "Best-record odds": (
        "The share of 1,000 simulated seasons in which your team "
        "finished with the league's best record (a tie counts)."
    ),
    "Beware": (
        "Where this team ranks in the league's bottom third on defense or ball "
        "security, and which teams are likely able to punish it. A Real threat needs both: they do the thing often and well, "
        "and their current rotation has players at the 60th percentile or "
        "better at it."
    ),
    "Real threat": (
        "The team does this often and well, and two or more rotation players "
        "are at the 60th percentile or better at it."
    ),
    "Star-dependent": (
        "The team does this often and well, but only one rotation player is at "
        "the 60th percentile or better at it: take him away and it is likely gone."
    ),
    "Latent": (
        "The team doesn't do this often and well, but two or more rotation "
        "players are at the 60th percentile or better at it, so a coach could "
        "lean on it."
    ),
    "Team-level threat": (
        "The team does this often and well, or its defense ranks in the top "
        "third at taking it away, with no single rotation player at the 60th "
        "percentile or better, or no player-level data for this skill."
    ),
}


# The Scouting tab's glossary, in the order it lists them: (heading, entries).
SCOUTING: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Play types",
        (
            ("Isolation", "One player takes his defender on alone while teammates clear out."),
            ("Transition", "A fast break: attacking before the defense is set."),
            (
                "P&R ball-handler",
                "Pick-and-roll: a teammate screens the ball-handler's defender, and the "
                "ball-handler finishes the play himself.",
            ),
            (
                "P&R roll man",
                "The same play, finished by the teammate who set the screen, rolling to the "
                "rim or stepping out to shoot.",
            ),
            ("Post-up", "Playing with his back to the basket, close in."),
            ("Spot-up", "Waiting in a spot for a pass, then shooting or driving off the catch."),
            ("Handoff", "Taking the ball straight out of a teammate's hands, usually on the run."),
            ("Cut", "Running to the basket without the ball and getting a pass for a quick shot."),
            ("Off-screen", "Running around teammates' screens, away from the ball, to get open."),
        ),
    ),
    (
        "Shot zones",
        (
            ("Rim", "Layups and dunks, inside the small arc under the basket."),
            ("Paint (non-rim)", "The rest of the painted lane: floaters and short hooks."),
            ("Mid-range", "Two-pointers from outside the paint."),
            ("Corner threes", "Threes from either corner, the shortest three on the court."),
            ("Above-the-break threes", "Every other three, around the top of the arc."),
        ),
    ),
    (
        "Reading the numbers",
        (
            (
                "Points per play",
                "Points scored each time a team finishes that kind of play. On defense it is "
                "what opponents score, so lower is better.",
            ),
            (
                "Percentile",
                "How a team ranks in the league: 100 is first, 50 the middle, 0 last. It always "
                "counts up toward better, on defense too.",
            ),
            (
                "Defending cuts (or any play)",
                "How well the team stops opponents on that play. A high percentile means "
                "opponents score little on it.",
            ),
            ("Ball security", "Avoiding turnovers."),
        ),
    ),
    (
        "Who can punish a weakness",
        tuple(
            (k, TERMS[k]) for k in ("Real threat", "Star-dependent", "Latent", "Team-level threat")
        ),
    ),
)


# The Finances page's Glossary tab, after the league's lines
# (payroll.HOW_TO_READ): (heading, entries). Rules are the 2023 labour deal's.
FINANCES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Contracts",
        (
            (
                "Guaranteed money",
                "Salary the team owes even if it cuts the player. Non-guaranteed money can "
                "be avoided by waiving him before a set date.",
            ),
            (
                "Player option (PO)",
                "The player decides whether to stay for that season or become a free agent.",
            ),
            (
                "Team option (TO)",
                "The team decides whether to keep the player for that season.",
            ),
            (
                "Rookie scale",
                "First-round picks sign set-price deals: two guaranteed seasons, then two "
                "team options.",
            ),
            (
                "Maximum contract",
                "The most one player can be paid: 25%, 30% or 35% of the cap in the first "
                "season, depending on his years in the league.",
            ),
            (
                "Extension",
                "New seasons added to a deal before it runs out, so the player never reaches "
                "free agency.",
            ),
            (
                "Two-way contract",
                "A cheap deal split between the NBA and the G League, up to 50 NBA games. It "
                "doesn't count against the cap.",
            ),
            (
                "Waive and stretch",
                "Cutting a player and spreading what he's still owed over more years: twice "
                "the seasons left, plus one.",
            ),
            (
                "Dead money",
                "Salary still on the books for a player who is no longer on the team.",
            ),
        ),
    ),
    (
        "Signing and keeping players",
        (
            (
                "Bird rights",
                "Lets a team go over the cap to re-sign its own player, usually after three "
                "seasons with him.",
            ),
            (
                "Mid-level exception",
                "A set amount a team over the cap can still spend on free agents. It shrinks "
                "above the first apron and disappears above the second.",
            ),
            (
                "Restricted free agent",
                "He can sign an offer elsewhere, but his team can match it and keep him.",
            ),
            (
                "Cap hold",
                "Space set aside for a team's own free agent until he signs or is let go.",
            ),
        ),
    ),
    (
        "Draft picks",
        (
            (
                "First and second round",
                "Every team starts with one pick in each round, each year. Teams trade them "
                "like players, up to seven drafts ahead.",
            ),
            (
                "Protected pick",
                "The team that traded it keeps it if it lands high enough. A top-5 protected "
                "pick only changes hands from 6th on.",
            ),
            (
                "Conveys",
                "The pick actually changes hands. If its protection stops it, the deal says "
                "what happens next: often it rolls to the next year or turns into "
                "second-round picks.",
            ),
            (
                "Pick swap",
                "The right to trade places: a team takes the better of its own pick and "
                "another team's.",
            ),
            (
                "Stepien rule",
                "A team can't trade picks in a way that could leave it without a first-round "
                "pick in two drafts in a row. It only covers future drafts, and another "
                "team's first counts.",
            ),
            (
                "Frozen pick",
                "A team over the second apron can't trade its first-round pick seven years out.",
            ),
        ),
    ),
)


def marked(label: str, term: str | None = None) -> dict:
    """Column-config kwargs for a jargon column: 'TS% ⓘ' plus hover text.
    `term` picks another entry's text when the label's own entry means
    something else there (a team's "AST%" is the team "Assist rate", not
    the player one)."""
    return {"label": f"{label} {MARK}", "help": TERMS[term or label]}


def described(label: str, term: str | None = None) -> dict:
    """Column-config kwargs for a familiar abbreviation: hover text, no mark.
    `term` as for marked."""
    return {"label": label, "help": TERMS[term or label]}
