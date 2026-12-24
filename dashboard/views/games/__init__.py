"""Games - every game, by day or by team, and one game in depth.

day.py    the page in the bar: a day's games (today's unless another is
          picked), the calendar, and one team's season
flags.py  the scouting flags under a day's upcoming games
game.py   one game: final score, box score and charts, on a page of its
          own that the bar doesn't list
"""

from dashboard.views.games.day import render
from dashboard.views.games.game import render as render_game

__all__ = ["render", "render_game"]
