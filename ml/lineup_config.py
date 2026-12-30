"""Every constant of the served model, lineup-v3, in one place.

Where they come from. Each value was chosen by backtest on seasons up to
2011-12 only: the team ratings on 1997-98 to 2011-12, the player side on
2005-06 to 2011-12. (The two back-to-back values were typed in, not fitted;
other values, zero included, score about the same.)
2012-13 to 2022-23 was the development test, looked at more than once, so
its scores flatter the model a little. 2023-24 to 2026-12-28 was then opened
once, with the model frozen and the pass rule written down first.

That exam, 4,171 games, against ridge-v2 on the same games:

                 lineup-v3   ridge-v2
    accuracy       0.6761      0.6596
    log loss       0.5983      0.6133
    Brier          0.2062      0.2126
    margin MAE      10.98       11.21

The log loss difference is -0.0150, 95% interval -0.0196 to -0.0100
(resampling dates). Both were given every result up to the day before each
game; a pick made days ahead does a little worse (docs/adr/0012).

Changing a value here changes every published probability: it needs a new
backtest and a new MODEL_VERSION in ml/predict.py.
"""

from core.constants import ADVANCED_STATS_FIRST_SEASON

# --- Which seasons the model reads ----------------------------------------------

# Team ratings start here, eleven seasons before the player side, so they
# have settled by the time the model first uses them.
FIRST_TEAM_SEASON = "1985-86"
# Lineups need plus-minus, which starts with this season.
FIRST_PLAYER_SEASON = ADVANCED_STATS_FIRST_SEASON
# The first season with a full set of earlier seasons to fit on, and the
# start of every backtest quoted for this model.
FIRST_PREDICTED_SEASON = "2005-06"

# --- Team ratings (ml/team_ratings.py) ------------------------------------------

# How far one night's three-point shooting, above or below the league's
# recent rate, is discounted from a margin: it is mostly luck.
THREE_POINT_LUCK_SHARE = 0.314
THREE_POINT_RATE_HALF_LIFE = 60  # in dates with games
WIN_BONUS = 2.65  # points added to the winner's margin
B2B_HOME_POINTS = -1.7  # what a back-to-back costs the home side
B2B_AWAY_POINTS = 1.3  # and what the visitor's gives it
TEAM_MARGIN_WINDOW = 12  # seasons the rating-to-margin fit trains on
TEAM_MARGIN_WARMUP = 5  # rated seasons before the first such fit
TEAM_MARGIN_ALPHA = 1.0
HOME_TREND_HALF_LIFE = 800  # games; follows the league's home edge
HOME_TREND_PRIOR = 100  # games of "no change" it starts from

# --- Who plays and for how long (ml/lineups.py) ---------------------------------

FAST_MINUTES_HALF_LIFE = 4  # games
SLOW_MINUTES_HALF_LIFE = 15  # games
PLAY_RATE_DECAY = 0.85  # weight kept by the past after each team game
# A player leaves the roster after this many team games missed in a row, or
# when he has not appeared this season after this many team games.
MAX_GAMES_MISSED = 60
MAX_UNSEEN_TEAM_GAMES = 30
AVAILABILITY_WINDOW = 5  # seasons the two fits below train on
TEAM_MINUTES = 240.0
MAX_PLAYER_MINUTES = 41.0  # nobody's share is raised past this

# --- What each player is worth (ml/player_values.py) ----------------------------

STAT_HALF_LIFE = 400  # days
LEAGUE_HALF_LIFE = 60  # days
RATE_PRIOR_MINUTES = 300.0  # minutes of a typical newcomer mixed into his rates
NEWCOMER_GAMES = 60  # "newcomer": fewer career games than this
NEWCOMER_LAST_SEASON = "2004-05"  # averaged up to here, before any backtest season
BOX_VALUE_WINDOW = 8  # seasons
BOX_VALUE_ALPHA = 100.0
# Expected minutes from which a player counts as in the rotation. The box
# weights are fitted with the rotation that really played (see box_values).
ROTATION_MINUTES = 15.0
ON_COURT_PRIOR_MINUTES = 3000.0  # weight of the box value against plus-minus
ON_COURT_HALF_LIFE = 500.0  # days
ON_COURT_HOME_EDGE = 3.0  # points

# --- The final fit (ml/lineup_model.py) -----------------------------------------

STACK_WINDOW = 8  # seasons
STACK_ALPHA = 20.0
# The first two player seasons have no fitted availability, so the final fit
# never trains on them.
UNFITTED_SEASONS = 2
