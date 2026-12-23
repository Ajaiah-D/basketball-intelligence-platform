"""Team colours as chart marks on the light theme."""

from core import teams
from dashboard.lib import theme as T


def test_every_team_mark_stands_out_on_the_light_page():
    for era in teams.eras():
        assert T.contrast(T.on_light(era.color), T.LIGHT["PAGE"]) >= 3.0, era


def test_silver_teams_turn_charcoal_and_strong_colours_stay():
    for code in ("SAS", "BKN"):
        assert T.contrast(T.on_light(T.team_color(code)), T.LIGHT["PAGE"]) >= 6.5
    assert T.on_light(T.team_color("CHI")) == T.team_color("CHI").lower()


def test_marks_keep_the_team_colour_on_the_dark_theme():
    assert T.team_mark("SAS") == T.team_color("SAS")
