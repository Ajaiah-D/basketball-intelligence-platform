"""The small logo and face icons (dashboard/lib/media.py) and the Overview
leaders card's short names."""

from dashboard.lib import media
from dashboard.views.overview import short_name


def test_logo_icon_carries_the_light_and_dark_background_logos(monkeypatch):
    monkeypatch.setattr(media, "_current_ids", lambda: {"SAS": 1610612759})
    html = media.logo_icon("SAS", 18)
    # The stylesheet shows one of the two, whichever suits the theme.
    for version, css in (("L", "bip-logo-l"), ("D", "bip-logo-d")):
        assert f"cdn.nba.com/logos/nba/1610612759/global/{version}/logo.svg" in html
        assert css in html
    assert "width:18px" in html


def test_logo_icon_falls_back_to_the_colour_dot_for_an_old_code(monkeypatch):
    # The NBA's logo files are today's: Seattle would get the Thunder logo.
    monkeypatch.setattr(media, "_current_ids", lambda: {"OKC": 1610612760})
    html = media.logo_icon("SEA", 18)
    assert "cdn.nba.com" not in html
    assert "border-radius:50%" in html


def test_face_icon_rings_the_headshot_in_the_team_colour():
    html = media.face_icon(1629029, "LAL", 52)
    assert "headshots/nba/latest/260x190/1629029.png" in html
    assert "width:52px" in html and "border-color:#" in html


def test_short_name_keeps_the_last_name_whole():
    assert short_name("Victor Wembanyama") == "V. Wembanyama"
    assert short_name("Karl-Anthony Towns") == "K. Towns"
    assert short_name("Nene") == "Nene"
