"""The theme's tokens and the rule that colours live only in theme.py."""

import re
import tomllib
from pathlib import Path

from dashboard.lib import theme as T

ROOT = Path(__file__).resolve().parent.parent
HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def test_kpi_note_sits_in_the_label_row_not_a_new_line():
    """A short qualifier ("latest season") rides on the label line so the
    card stays the same height as its neighbours; `sub` is the extra line."""
    html = T.kpi("Play-by-play games", "20", note="latest season")
    assert '<span class="bip-kpi-note">latest season</span>' in html
    assert "bip-kpi-sub" not in html


def test_rgba_turns_a_hex_token_into_a_css_colour():
    assert T.rgba("#3987e5", 0.45) == "rgba(57,135,229,0.45)"
    assert T.rgba(T.CRITICAL, 0.2) == "rgba(208,59,59,0.2)"


def test_rgba_of_a_theme_token_mixes_in_css_so_it_follows_the_theme():
    assert T.rgba(T.INK, 0.12) == "color-mix(in srgb, var(--bip-ink) 12%, transparent)"


def test_the_dim_court_tokens():
    assert T.DARK["PAGE"] == "#1d232c"
    assert T.DARK["SIDEBAR"] == "#181d25"
    assert T.DARK["SURFACE"] == "#262d38"
    assert T.DARK["SURFACE_2"] == "#2f3744"
    assert T.DARK["INK"] == "#FBF5E9"
    assert T.DARK["BRAND"] == "#f08a3c"
    assert T.SERIES[0] == T.ACCENT


def test_tokens_are_css_variables_with_a_dark_and_a_light_value():
    assert set(T.DARK) == set(T.LIGHT)
    assert T.PAGE == "var(--bip-page)"
    assert T.SURFACE_2 == "var(--bip-surface-2)"
    for name in T.DARK:
        var = name.lower().replace("_", "-")
        assert f"--bip-{var}: {T.DARK[name]};" in T.CSS
        assert f"--bip-{var}: light-dark({T.LIGHT[name]}, {T.DARK[name]});" in T.CSS


def test_charts_get_real_colours_dark_outside_a_run():
    assert T.DARK["INK"] == T.CHART.INK
    assert T.DARK["GRID"] == T.CHART.GRID


def test_no_hex_colour_outside_theme_py():
    offenders = []
    for path in (ROOT / "dashboard").rglob("*.py"):
        if path.name == "theme.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HEX.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{n}")
    assert offenders == []


def test_config_toml_mirrors_the_tokens():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    for section, tokens in ((config["theme"], T.DARK), (config["theme"]["light"], T.LIGHT)):
        assert section["backgroundColor"] == tokens["PAGE"]
        assert section["secondaryBackgroundColor"] == tokens["SURFACE"]
        assert section["textColor"] == tokens["INK"]
        assert section["dataframeHeaderBackgroundColor"] == tokens["SURFACE_2"]
        assert section["dataframeBorderColor"] == tokens["GRID"]


def test_controls_use_pink_on_dark_and_raspberry_on_light():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["theme"]["primaryColor"] == T.DARK["HERE"]
    assert config["theme"]["light"]["primaryColor"] == T.CONTROL_LIGHT


def test_text_colours_are_readable_on_page_and_cards():
    """WCAG's 4.5:1 for small text, on both themes."""
    for tokens in (T.DARK, T.LIGHT):
        for ink in ("INK", "INK_2", "MUTED", "BRAND"):
            for ground in ("PAGE", "SURFACE"):
                assert T.contrast(tokens[ink], tokens[ground]) >= 4.5, (ink, ground)
    assert T.contrast(T.CONTROL_LIGHT, T.LIGHT["PAGE"]) >= 4.5


def test_css_has_no_leftover_near_black_surfaces():
    for old in ("#0d0d0d", "#1a1a19", "#1e1e1d", "#171716", "#1b1b1a", "#101010"):
        assert old not in T.CSS


def test_team_ink_darkens_team_colours_only_on_the_light_theme():
    c = T.team_color("LAL")
    ink = T.team_ink("LAL")
    assert ink.startswith("light-dark(#") and ink.endswith(f", {c})")


def test_the_app_menu_is_not_hidden():
    """The menu is the only place a visitor can switch between light and dark."""
    assert "MainMenu" not in T.CSS
