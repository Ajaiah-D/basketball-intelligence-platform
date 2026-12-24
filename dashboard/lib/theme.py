"""Design tokens and global CSS. A dark theme on a mid-tone slate, not black:
the page, cards and tables sit a few steps apart so the eye can tell them
apart without a bright border. BRAND (orange) marks headings and numbers and
HERE (pink) marks the current page, tab or control. ACCENT (SERIES[0],
blue) is kept for chart data and links only; team colours carry the rest. Chart palette values are the validated dark-mode steps
from the dataviz reference palette. Team colors are brand-adjacent hues tuned
for legibility on the dark surface (identity accents on UI chrome, not chart
series colors)."""

import html
import math

from core import teams
from dashboard.lib import page_art

# Categorical series slots (dark-surface steps, fixed order - never cycle).
# This is the reference palette's own slot order: blue, orange, aqua,
# yellow, magenta, green, violet, red. An earlier shuffle of these same
# eight colours put red next to magenta and green next to yellow, pairs too
# close to tell apart (the red/magenta pair measured a perceptual distance
# of 7.8 against a floor of 15, so even full-colour vision struggled). The
# order is what makes adjacent slots legible, so keep it.
#
# Validated against SURFACE (#262d38) with the dataviz validator, dark mode.
# Before (the old near-black surface, #1a1a19): every check passed. On the
# lighter slate only the contrast check moved: the green in slot 6 measured
# 2.8:1 against the 3:1 floor, so it went from #008300 to #008900 (3.0:1).
# Nothing else changed; the lightness band, chroma floor, adjacent CVD
# separation (worst 8.4, above the 8 target) and the normal-vision floor
# (worst 19.3) are the same as before.
SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008900", "#9085e9", "#e66767"]

ACCENT = SERIES[0]  # blue - primary/emphasis hue
DIVERGE_POS = "#3987e5"  # diverging pair: blue <-> red
DIVERGE_NEG = "#e66767"
# Hot and cold: a game (or season) at or above the player's own average, or
# below it. The diverging pair read as temperature, red hot and blue cold.
# Not GOOD/CRITICAL: a cold night is not an error state.
HOT = DIVERGE_NEG
COLD = DIVERGE_POS
GOOD = "#0ca30c"  # status - reserved, never a series color
CRITICAL = "#d03b3b"

# The neutral tokens come in two sets: DARK (the default look) and LIGHT
# (the secondary theme a visitor can pick in the app menu, or gets when the
# device is set to light). The names below are CSS variables, not colours:
# the stylesheet defines each one with light-dark(), and Streamlit marks the
# app with the active colour scheme, so every card, table and inline style
# switches the moment the visitor switches, with no rerun. Plotly can't read
# a CSS variable, so charts take real colours from CHART instead.
#
# The colours blend the site's slate and orange with the media brand's palette
# (Midnight Ink, Warm Ivory, Signature Pink, Muted Sage, Deep Raspberry, Warm
# Stone), one job each: ivory and ink are the light page and all text, BRAND
# (orange) marks headings, tiles and numbers, and HERE (pink) marks where you
# are: the current page, tab or selected control. Pink stays out of charts,
# where it would read as the red that marks a hot game or a bad rank.
DARK = {
    "PAGE": "#1d232c",  # page plane (slate, blue-tinted)
    "SIDEBAR": "#181d25",  # top bar and phone sidebar, a step darker than the page
    "SURFACE": "#262d38",  # card / chart surface, popovers
    "SURFACE_2": "#2f3744",  # table headers, sticky columns, hover
    "INK": "#FBF5E9",  # primary text
    "INK_2": "#d3cfc7",  # secondary text
    "MUTED": "#9ba6b2",  # axis / labels
    "GRID": "#353e4b",  # hairline gridlines
    "BASELINE": "#4b5664",  # axis baseline / de-emphasis marks
    # Quiet mid gray for marks that must recede but still show: between MUTED
    # and BASELINE, 3:1 against SURFACE (the over-the-cap line, a median bar).
    "NEUTRAL": "#6b7787",
    "BORDER": "rgba(251,245,233,0.10)",
    "BRAND": "#f08a3c",  # headings' bars, tile edges, numbers, chips
    "HERE": "#FC5D85",  # current page, tab, selected control
}
LIGHT = {
    "PAGE": "#FBF5E9",
    "SIDEBAR": "#fffdf9",
    "SURFACE": "#fffdf9",
    "SURFACE_2": "#f4eee1",
    "INK": "#0F1817",
    "INK_2": "#33423f",
    "MUTED": "#526562",
    "GRID": "#e8e2d5",
    "BASELINE": "#C2BDB2",
    "NEUTRAL": "#87908b",
    "BORDER": "rgba(15,24,23,0.13)",
    "BRAND": "#b4500f",  # darker, so orange text holds up on ivory (4.7:1)
    "HERE": "#FC5D85",
}
# Pink text is too faint on ivory, so Streamlit's own controls, which colour
# their text, use the brand's raspberry there (config.toml primaryColor).
CONTROL_LIGHT = "#A91A47"


def _var(name: str) -> str:
    return f"var(--bip-{name.lower().replace('_', '-')})"


PAGE = _var("PAGE")
SIDEBAR = _var("SIDEBAR")
SURFACE = _var("SURFACE")
SURFACE_2 = _var("SURFACE_2")
INK = _var("INK")
INK_2 = _var("INK_2")
MUTED = _var("MUTED")
GRID = _var("GRID")
BASELINE = _var("BASELINE")
NEUTRAL = _var("NEUTRAL")
BORDER = _var("BORDER")
BRAND = _var("BRAND")
HERE = _var("HERE")
AVATAR_BG = SURFACE_2  # behind a headshot, where the photo's transparent edges show

# Two-digit hex alpha suffixes for a "#rrggbb" token (f"{color}{TINT_ALPHA}"):
# the tinted fill of a chip or an initials disc (0x26, about 15%) and a
# chip's border (0x40, 25%).
TINT_ALPHA = "26"
TINT_BORDER_ALPHA = "40"

RADIUS = "2px"  # sharp, not rounded - the site-wide corner radius for every
# custom card/chip/badge/hero shape (native widgets get the
# same value via [theme] baseRadius/buttonRadius in
# .streamlit/config.toml, so nothing looks half-rounded)

FONT = '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif'
# Headings and the big numbers: a condensed sports display face.
DISPLAY_FONT = '"Barlow Condensed", "Arial Narrow", system-ui, sans-serif'
FONTS_URL = (
    "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800"
    "&family=Barlow+Condensed:wght@600;700;800&display=swap"
)


def team_color(abbr: str) -> str:
    """The team's identity colour from the team_codes seed: one recognizable
    colour per franchise, historical codes included, brightened where the
    true primary is too dark to read on the dark surface. NEUTRAL for a code
    the seed doesn't know."""
    try:
        return teams.color(abbr)
    except KeyError:
        return DARK["NEUTRAL"]  # a real colour: charts use this too


def team_ink(abbr: str) -> str:
    """The team colour for text: as is on the dark theme, and 40% darker on
    the light one, where the brightened golds and greens are too faint to
    read on white."""
    c = team_color(abbr)
    h = c.lstrip("#")
    dark = "#" + "".join(f"{round(int(h[i : i + 2], 16) * 0.6):02x}" for i in (0, 2, 4))
    return f"light-dark({dark}, {c})"


def rgba(color: str, alpha: float) -> str:
    """A colour at the given opacity, so a translucent tint is derived from
    its token instead of retyped. A "#rrggbb" colour becomes rgba(), which
    Plotly reads too; a theme token (a CSS variable) becomes a CSS
    color-mix(), so the tint follows the visitor's theme."""
    if not color.startswith("#"):
        return f"color-mix(in srgb, {color} {alpha * 100:g}%, transparent)"
    h = color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha:g})"


def is_light() -> bool:
    """Whether this visitor's page is in the light theme (False outside a
    Streamlit run, and when the browser hasn't said)."""
    try:
        import streamlit as st

        return st.context.theme.type == "light"
    except Exception:
        return False


def _luminance(color: str) -> float:
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """WCAG contrast between two "#rrggbb" colours, 1 to 21."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# How far a team's marks must stand out from the light page. Silver teams (the
# Spurs, the Nets) go on to charcoal: a merely darker silver still looks like
# a gridline, and black is their own colour anyway.
_MARK_MIN = 3.0
_SILVER_MIN = 6.5


def on_light(color: str) -> str:
    """A team colour made readable as a mark on the light page: the same hue,
    darkened only as far as it needs."""
    parts = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    target = _SILVER_MIN if max(parts) - min(parts) < 24 else _MARK_MIN
    out = color
    for step in range(100, 0, -2):
        out = "#" + "".join(f"{round(p * step / 100):02x}" for p in parts)
        if contrast(out, LIGHT["PAGE"]) >= target:
            break
    return out


def team_mark(abbr: str) -> str:
    """The team's colour for chart marks (dots, crosses), as a real colour for
    this visitor's theme."""
    c = team_color(abbr)
    return on_light(c) if is_light() else c


def _lab(color: str) -> tuple[float, float, float]:
    """CIELAB (D65), where equal distances look about equally different."""
    h = color.lstrip("#")
    r, g, b = (
        v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        for v in (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    )
    x, y, z = (
        v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116
        for v in (
            (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505,
            0.2126 * r + 0.7152 * g + 0.0722 * b,
            (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089,
        )
    )
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


_MARKS_APART = 40.0  # closer than this, two teams' dots read as one colour


def marks_apart(a: str, b: str) -> bool:
    return math.dist(_lab(a), _lab(b)) >= _MARKS_APART


def team_mark_pair(away: str, home: str) -> tuple[str, str]:
    """Two teams' chart marks on one chart. When their colours are too close
    to tell apart, the home team takes a neutral or, against a silver team,
    the accent blue."""
    first, second = team_mark(away), team_mark(home)
    for color in (second, CHART.INK, ACCENT):
        if marks_apart(first, color):
            return first, color
    return first, second


class _Chart:
    """The neutral tokens as real colours for this visitor's theme, read at
    the moment a chart is built (CHART.INK, CHART.GRID, ...). Right on every
    run; a chart drawn just before a theme switch keeps its colours until the
    next click reruns the page."""

    def __getattr__(self, name: str) -> str:
        palette = LIGHT if is_light() else DARK
        try:
            return palette[name]
        except KeyError:
            raise AttributeError(name) from None


CHART = _Chart()


def _declare(values: dict[str, str]) -> str:
    return " ".join(f"--bip-{k.lower().replace('_', '-')}: {v};" for k, v in values.items())


# :root holds the dark set for anything drawn outside the app container;
# inside it, light-dark() follows the colour scheme Streamlit sets there.
TOKEN_CSS = (
    f":root {{ {_declare(DARK)} }}\n"
    f".stApp {{ {_declare({k: f'light-dark({LIGHT[k]}, {DARK[k]})' for k in DARK})} }}"
)


def team_dot(abbr: str, size: int = 9) -> str:
    return (
        f'<span style="display:inline-block;width:{size}px;height:{size}px;'
        f"border-radius:50%;background:{team_color(abbr)};"
        f'margin-right:6px;vertical-align:baseline"></span>'
    )


CSS = f"""
<style>
@import url('{FONTS_URL}');
{TOKEN_CSS}
/* ---- global chrome ---- */
/* The app menu stays visible: it holds the System / Light / Dark switch. */
footer {{ visibility: hidden; }}
/* ---- top bar: brand on the left, page links centred ---- */
header[data-testid="stHeader"] {{ background: {SIDEBAR}; border-bottom: 2px solid {HERE};
                                   height: 3.25rem; }}
header[data-testid="stHeader"] [data-testid="stToolbar"]::before {{
  content: "BASKETBALL IQ"; white-space: pre; align-self: center;
  padding-left: 2.35rem; background: {page_art.LOGO} left center / 1.85rem no-repeat;
  font-family: {DISPLAY_FONT}; font-weight: 800; font-size: 1.3rem; letter-spacing: .03em;
  color: {INK}; margin: 0 1.5rem 0 .25rem; }}
/* The brand takes room Streamlit doesn't know about, so the rest of the bar
   has to shrink to what's left, or the app menu (the theme switch) is pushed
   off the right edge. The right side is at least as wide as the brand, which
   keeps the links centred on the page. */
[data-testid="stToolbar"]::before {{ flex: none; }}
[data-testid="stToolbar"] > div {{ flex: 1 1 0; min-width: 0; width: auto; }}
[data-testid="stTopNav"] {{ justify-content: center; }}
[data-testid="stTopNav"] + div {{ min-width: 186px; justify-content: flex-end; }}
[data-testid="stTopNav"] a {{ padding: 0 .55rem; height: 3.25rem; display: flex; align-items: center;
                              font-weight: 600; color: {INK_2}; border-radius: 0; }}
[data-testid="stTopNav"] a:hover {{ color: {INK}; background: {rgba(INK, 0.06)}; }}
[data-testid="stTopNav"] a[aria-current="page"] {{ color: {INK};
  box-shadow: inset 0 -4px 0 {HERE}; }}
.stApp {{ background: {PAGE}; }}
/* A warm tint behind the page title. It scrolls away with the page and has
   faded out before the content. */
[data-testid="stMain"] {{ overflow-x: hidden; background-attachment: local;
  background-repeat: no-repeat; background-size: 100% 340px;
  background-image: linear-gradient(180deg, {rgba(HERE, 0.11)}, {rgba("#f08a3c", 0.06)} 45%, transparent); }}
/* Two line drawings, neither ever behind a chart, a table or text: a centre
   circle hanging from the top bar between the title and the season box
   (whatever starts higher covers it), and a pitch meeting a court at the foot
   of the page, in room of its own. */
[data-testid="stMainBlockContainer"] {{ position: relative; z-index: 0; }}
[data-testid="stMainBlockContainer"]::before, [data-testid="stMainBlockContainer"]::after {{
  content: ""; position: absolute; z-index: -1; left: 50%; transform: translateX(-50%);
  pointer-events: none; }}
[data-testid="stMainBlockContainer"]::before {{ top: 3.25rem; width: 320px; height: 160px;
  background: light-dark({rgba(CONTROL_LIGHT, 0.2)}, {rgba(DARK["HERE"], 0.19)});
  mask: {page_art.CENTRE_CIRCLE} center top / contain no-repeat; }}
[data-testid="stMainBlockContainer"]::after {{ bottom: 0; width: min(100%, 640px); height: 320px;
  background: light-dark({rgba(CONTROL_LIGHT, 0.38)}, {rgba(DARK["HERE"], 0.34)});
  mask: {page_art.PITCH_TO_COURT} center / contain no-repeat; }}
/* Scales with the viewport instead of a fixed cap: a flat 1180px used under
   half the width of a 2560px monitor and left huge dead gutters. The vw term
   does the scaling, the px term stops lines and wide tables from stretching
   to an unreadable width on ultrawide displays. */
.block-container {{ padding-top: 4.4rem; padding-bottom: 24rem;
                    max-width: min(94vw, 1780px); }}
html, body, [class*="css"] {{ font-family: {FONT}; }}
h1, h2, h3, h4 {{ font-family: {DISPLAY_FONT}; letter-spacing: .005em; }}
h1, h2, h3 {{ font-weight: 800; }}
h2 {{ font-size: 2.3rem; text-transform: uppercase; }}
h4 {{ font-weight: 700; font-size: 1.45rem; text-transform: uppercase; }}
/* the big numbers and titles drawn by this file's own cards */
.bip-hero-title, .bip-kpi-value, .bip-val, .bip-hero-spot .val, .bip-pc-val,
.bip-box-head .sc, .bip-game-line .sc, .bip-score .sc, .bip-lead-val {{
  font-family: {DISPLAY_FONT}; letter-spacing: .01em; }}
/* accent bar before section headers (the h4 "#### ..." markdown blocks) */
[data-testid="stMarkdownContainer"] h4::before {{
  content: ""; display: inline-block; width: 4px; height: .95em;
  background: {BRAND};
  border-radius: 2px; margin-right: .55rem; vertical-align: -0.12em;
}}
/* Phones: the top bar folds into this slide-out sidebar. */
[data-testid="stSidebar"] {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
[data-testid="stSidebarNav"] a {{ border-radius: 0; padding: .45rem .75rem; margin: 1px 0;
                                  border-left: 3px solid transparent; }}
[data-testid="stSidebarNav"] a span {{ color: {INK_2}; font-weight: 500; }}
[data-testid="stSidebarNav"] a:hover {{ background: {rgba(INK, 0.05)}; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {rgba(HERE, 0.12)};
                                                       border-left-color: {HERE}; }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: {INK}; font-weight: 700; }}

/* ---- hero banner ---- */
.bip-hero {{
  position: relative; overflow: hidden;
  background:
    radial-gradient(600px 260px at 88% 20%, {rgba(BRAND, 0.14)}, transparent 60%),
    {SURFACE};
  border: 1px solid {rgba(BRAND, 0.30)};
  border-radius: {RADIUS};
  padding: 1.4rem 1.6rem;
  margin-bottom: 1rem;
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
}}
.bip-hero-title {{ font-size: 2.5rem; font-weight: 800; text-transform: uppercase;
                   color: {INK}; line-height: 1.15; }}
.bip-hero-sub {{ font-size: .85rem; color: {INK_2}; margin-top: .3rem; }}
.bip-hero-spot {{ display: flex; align-items: center; gap: .8rem; text-align: right; }}
.bip-hero-spot .lbl {{ font-size: .68rem; text-transform: uppercase; letter-spacing: .08em;
                       color: {MUTED}; font-weight: 700; }}
.bip-hero-spot .name {{ font-size: 1.05rem; font-weight: 800; color: {INK}; }}
.bip-hero-spot .val {{ font-size: 1.35rem; font-weight: 800; color: {BRAND};
                       font-variant-numeric: tabular-nums; }}

/* ---- cards ---- */
/* No outline: a card is set apart by its shade and the space around it. */
.bip-card {{
  background: {SURFACE};
  border: 1px solid transparent;
  border-radius: {RADIUS};
  padding: 1.1rem 1.3rem;
  margin-bottom: 1rem;
  transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}}
.bip-card:hover {{
  transform: translateY(-2px);
  border-color: {rgba(INK, 0.12)};
  box-shadow: 0 8px 28px rgba(0,0,0,.35);
}}
.bip-card h4 {{
  margin: 0 0 .5rem 0; font-size: .78rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: .08em; color: {MUTED};
}}
.bip-card h4::before {{ content: none; }}

/* ---- KPI tiles ---- */
.bip-kpi {{ border-left: 3px solid {BRAND}; container-type: inline-size; }}
/* The label and its note share a line while both fit; in a narrow tile the
   note wraps under the label instead of squeezing it (it used to break
   "PLAY-BY-PLAY GAMES" into four lines and push the note out of the box). */
.bip-kpi-label {{ font-size: .72rem; text-transform: uppercase; letter-spacing: .08em;
                  color: {MUTED}; font-weight: 600;
                  display: flex; flex-wrap: wrap; justify-content: space-between;
                  align-items: baseline; gap: .1rem .5rem; }}
.bip-kpi-label > span:first-child {{ flex: 1 1 auto; min-width: 0; }}
.bip-kpi-note  {{ text-transform: none; letter-spacing: 0; font-weight: 500;
                  color: {MUTED}; flex: 0 1 auto; min-width: 0; }}
/* Sized by the tile's own width (cqi) and never wrapped: six tiles across
   the Team page left about 80px each, and a fixed 2.4rem broke "117.7"
   and "$196.1M" in two. */
.bip-kpi-value {{ font-size: clamp(1.25rem, 28cqi, 2.4rem); white-space: nowrap; font-weight: 700; color: {INK}; line-height: 1.2;
                  font-variant-numeric: tabular-nums; }}
.bip-kpi-sub   {{ font-size: .75rem; color: {INK_2}; }}
/* Equal-height KPI rows. Streamlit already stretches each column to the
   row's height, but the card inside stays as tall as its own content, so a
   tile with a sub-line stood taller than its neighbours. Every wrapper
   between the column and the card is made a growing flex box so the card
   fills the column. */
[data-testid="stColumn"] [data-testid="stElementContainer"]:has(.bip-kpi) {{
  flex: 1 1 auto; display: flex; }}
[data-testid="stColumn"] [data-testid="stElementContainer"]:has(.bip-kpi) [data-testid="stMarkdown"],
[data-testid="stColumn"] [data-testid="stElementContainer"]:has(.bip-kpi) [data-testid="stMarkdown"] > div,
[data-testid="stColumn"] [data-testid="stElementContainer"]:has(.bip-kpi) [data-testid="stMarkdownContainer"] {{
  flex: 1 1 auto; display: flex; flex-direction: column; width: 100%; }}
[data-testid="stColumn"] .bip-kpi {{ flex: 1 1 auto; }}

/* ---- explanation icon (glossary.py terms) ----
   The bubble inherits nothing from an uppercase, letter-spaced card title:
   it resets case, spacing and size itself. Shown on :focus too, so a tap
   opens it on a phone. */
.bip-tip {{ position: relative; display: inline-flex; align-items: center;
            justify-content: center; width: 13px; height: 13px; margin-left: 6px;
            border: 1px solid {MUTED}; border-radius: 50%; color: {MUTED};
            font-size: 9px; font-weight: 700; font-style: normal; line-height: 1;
            text-transform: none; letter-spacing: 0; vertical-align: 1px;
            cursor: help; outline: none; }}
.bip-tip:hover, .bip-tip:focus {{ color: {INK}; border-color: {INK}; }}
.bip-tip::after {{ content: attr(data-tip); position: absolute; z-index: 1000;
                   left: -8px; top: calc(100% + 8px); width: max-content;
                   max-width: 260px; padding: .5rem .65rem;
                   background: {SURFACE}; color: {INK}; border: 1px solid {BORDER};
                   border-radius: {RADIUS}; box-shadow: 0 6px 24px rgba(0,0,0,.45);
                   font-size: .78rem; font-weight: 400; line-height: 1.4;
                   text-align: left; white-space: normal;
                   display: none; pointer-events: none; }}
/* display, not opacity: a hidden bubble must take no space, or it widens a
   scrolling table (lib/tables.py) with blank room past its last column */
.bip-tip:hover::after, .bip-tip:focus::after {{ display: block; }}

/* ---- Arcade player card: everything stacked down the middle ---- */
.bip-pc {{ text-align: center; padding: 1.2rem 1rem 1.1rem; }}
.bip-pc-name {{ font-size: 1.45rem; font-weight: 800; color: {INK}; margin-top: .55rem;
                line-height: 1.2; white-space: nowrap; overflow: hidden;
                text-overflow: ellipsis; }}
.bip-pc-meta {{ display: flex; justify-content: center; flex-wrap: wrap; gap: .3rem .5rem;
                margin-top: .45rem; font-size: .9rem; color: {INK_2}; }}
.bip-pc-meta b {{ color: {INK}; }}
.bip-pc-val {{ margin-top: .85rem; padding-top: .75rem; border-top: 1px solid {BORDER};
               font-size: 2.2rem; font-weight: 800; line-height: 1.1;
               font-variant-numeric: tabular-nums; }}
.bip-pc-val .lbl {{ display: block; margin-top: .25rem; font-size: .7rem; font-weight: 700;
                    color: {MUTED}; text-transform: uppercase; letter-spacing: .08em; }}

.bip-credit {{ display: block; margin-top: .6rem; font-size: .68rem; color: {MUTED} !important;
               white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
/* Starting Five: the lineup as a row of faces, and the final record */
.bip-five-record {{ font-family: {DISPLAY_FONT}; font-size: 4.6rem; font-weight: 800;
                    line-height: 1; color: {INK}; }}
.bip-empty {{ display: inline-block; width: 56px; height: 56px; border-radius: 50%;
              vertical-align: middle; border: 2px dashed {BASELINE}; }}
.bip-empty.now {{ border: 2px solid {HERE}; }}
.bip-mates {{ display: flex; flex-wrap: wrap; gap: .9rem; }}
.bip-mate {{ width: 68px; text-align: center; }}
.bip-mate small {{ display: block; font-size: .72rem; color: {INK_2}; margin-top: .2rem;
                   white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

/* ---- leader rows ---- */
.bip-row {{ display: flex; align-items: baseline; gap: .55rem; padding: .42rem 0;
            border-bottom: 1px solid {rgba(INK, 0.06)}; }}
.bip-row:last-child {{ border-bottom: none; }}
.bip-rank {{ width: 1.35rem; height: 1.35rem; border-radius: 50%; flex: none;
             display: inline-flex; align-items: center; justify-content: center;
             color: {MUTED}; font-size: .72rem; font-weight: 700;
             font-variant-numeric: tabular-nums; align-self: center;
             background: {rgba(INK, 0.06)}; }}
.bip-name {{ flex: 1; min-width: 0; font-weight: 600; font-size: .88rem; color: {INK};
             white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.bip-team {{ flex: none; color: {MUTED}; font-size: .72rem; font-weight: 700; }}
/* flex: none, so a narrow card shortens the name, never the number. */
.bip-val  {{ flex: none; font-weight: 700; font-size: 1.15rem; color: {INK}; font-variant-numeric: tabular-nums; }}

/* Leader cards wrap two by two instead of squeezing. Four across beside an
   open sidebar on a laptop-width window left each card about 100px wide:
   the names vanished, the numbers ran off the edge and "REBOUNDS" split
   mid-word. A row of four goes straight to two by two (never three and a
   lone fourth) once the row is under 780px, sized by the row's own width. */
[data-testid="stHorizontalBlock"]:has(.bip-row) {{ flex-wrap: wrap; container-type: inline-size; }}
@container (max-width: 780px) {{
  [data-testid="stColumn"]:has(.bip-row) {{
    flex: 1 1 calc(50% - 1rem) !important; min-width: calc(50% - 1rem) !important; }}
}}
/* On a phone two across left each card about 160px, cutting every name to
   "Luka D...". Under 520px the cards stack one per row, full names showing. */
@container (max-width: 520px) {{
  [data-testid="stColumn"]:has(.bip-row) {{
    flex: 1 1 100% !important; min-width: 100% !important; }}
}}
/* KPI tiles do the same in a very narrow row (under 560px, e.g. beside an
   open sidebar on a small laptop), where "20%" split over two lines. */
[data-testid="stHorizontalBlock"]:has(.bip-kpi) {{ flex-wrap: wrap; container-type: inline-size; }}
@container (max-width: 560px) {{
  [data-testid="stColumn"]:has(.bip-kpi) {{
    flex: 1 1 calc(50% - 1rem) !important; min-width: calc(50% - 1rem) !important; }}
}}
/* Last resort for a card that is still tight: drop the team code before
   the name or the number gets cut. Sized by the card's own width. */
.bip-card:has(.bip-row) {{ container-type: inline-size; }}
@container (max-width: 150px) {{
  .bip-team {{ display: none; }}
}}

/* ---- team band (team_band): a Team or Player page's header, tinted in the
   team's colour from the left and fading into the card surface ---- */
.bip-band {{ display: flex; align-items: center; gap: 16px; padding: 1rem 1.3rem;
             margin: .4rem 0 1rem; border-radius: {RADIUS}; border-left: 4px solid; }}
.bip-band-title {{ font-family: {DISPLAY_FONT}; font-size: 2.2rem; font-weight: 800;
                   text-transform: uppercase; line-height: 1.05; color: {INK}; }}
.bip-band-sub {{ font-size: .85rem; color: {INK_2}; margin-top: .3rem; }}

/* ---- logos and faces (media.logo_icon, media.face_icon) ---- */
.bip-logo {{ display: inline-grid; flex: none; vertical-align: -0.2em; margin-right: 7px; }}
/* Each logo is drawn twice, the NBA's light-background and dark-background
   versions, and the theme shows one. Only a colour can follow the theme
   (light-dark()), so each version is masked by a colour that is either solid
   or clear. */
.bip-logo-l, .bip-logo-d {{ grid-area: 1 / 1; width: 100%; height: 100%; object-fit: contain;
                           background: center / contain no-repeat; }}
.bip-logo-l {{ mask-image: linear-gradient(light-dark(#000, transparent), light-dark(#000, transparent)); }}
.bip-logo-d {{ mask-image: linear-gradient(light-dark(transparent, #000), light-dark(transparent, #000)); }}
.bip-face {{ display: inline-block; flex: none; border-radius: 50%; border: 2px solid;
             background-position: center 12%; background-size: 135%;
             background-repeat: no-repeat; }}
/* a leaders card's first row: face and the number large on top, the full
   name and team under them, so a narrow card never cuts the leader's name */
.bip-lead {{ padding: .1rem 0 .7rem; margin-bottom: .2rem;
             border-bottom: 1px solid {rgba(INK, 0.08)}; }}
.bip-lead-top {{ display: flex; align-items: center; justify-content: space-between;
                 gap: .5rem; }}
.bip-lead-name {{ margin-top: .45rem; font-weight: 700; font-size: .95rem; color: {INK};
                  line-height: 1.25; }}
.bip-lead-team {{ display: flex; align-items: center; font-size: .72rem; font-weight: 700;
                  color: {MUTED}; margin-top: .1rem; }}
.bip-lead-val {{ flex: none; font-size: 2.5rem; font-weight: 800; line-height: 1;
                 font-variant-numeric: tabular-nums; }}

/* ---- chips / dots ---- */
.bip-chip {{ display: inline-block; padding: 3px 12px; border-radius: {RADIUS};
             background: {rgba(BRAND, 0.16)}; color: {BRAND};
             font-size: .75rem; font-weight: 700; letter-spacing: .02em;
             border: 1px solid {rgba(BRAND, 0.25)}; }}
.dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 3px; }}
.dot-w {{ background: {GOOD}; box-shadow: 0 0 6px {rgba(GOOD, 0.5)}; }}
.dot-l {{ background: {CRITICAL}; }}

/* ---- score cards ---- */
.bip-game {{ background: {SURFACE};
             border: 1px solid transparent; border-radius: {RADIUS};
             padding: .8rem 1rem; margin-bottom: .8rem;
             transition: transform .15s ease, border-color .15s ease; }}
.bip-game:hover {{ transform: translateY(-2px); border-color: {rgba(INK, 0.12)}; }}
.bip-game-date {{ font-size: .68rem; color: {MUTED}; text-transform: uppercase;
                  letter-spacing: .06em; margin-bottom: .35rem; font-weight: 700; }}
.bip-game-line {{ display: flex; justify-content: space-between; align-items: center;
                  padding: .12rem 0; font-size: .95rem; }}
.bip-game-line .tm {{ font-weight: 600; color: {INK_2}; }}
/* the losing side fades, so the result reads at a glance */
.bip-game-line .tm:not(.winner), .bip-game-line .sc:not(.winner) {{ opacity: .5; }}
.bip-game-line .tm.winner {{ color: {INK}; font-weight: 800; }}
.bip-game-line .sc {{ font-weight: 700; font-size: 1.2rem; font-variant-numeric: tabular-nums; color: {INK_2}; }}
.bip-game-line .sc.winner {{ color: {INK}; font-weight: 800; }}
/* a game to come: neither side faded, and no lift, since it doesn't open */
.bip-game.next .bip-game-line .tm {{ opacity: 1; color: {INK}; font-weight: 700; }}
/* the model's chance sits where a finished game has its score */
.bip-game.next .sc {{ opacity: 1; color: {MUTED}; }}
.bip-game.next .sc.pick {{ font-size: 1.55rem; line-height: 1.1; color: {BRAND}; }}
.bip-game-foot .pick {{ color: {INK}; font-weight: 700; font-size: .88rem; }}
.bip-game.next:hover {{ transform: none; border-color: transparent; }}
.bip-game-foot {{ font-size: .78rem; color: {MUTED}; margin-top: .35rem; }}

/* lib/cards.py game_grid: each card is covered by an invisible button */
[class*="st-key-game_grid_"] {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .8rem; }}
[class*="st-key-game_grid_"] .bip-game {{ margin-bottom: 0; }}
[class*="st-key-game_grid_"] [data-testid="stMarkdownContainer"] {{ margin-bottom: 0; }}
[class*="st-key-gamecard_"] {{ position: relative; }}
[class*="st-key-gamecard_"]:hover .bip-game {{ transform: translateY(-2px);
                                             border-color: {rgba(BRAND, 0.55)}; }}
[class*="st-key-gamecard_"] [class*="st-key-open_game_"] {{ position: absolute; inset: 0;
                                             width: 100%; height: 100%; }}
[class*="st-key-open_game_"] * {{ width: 100%; height: 100%; }}
[class*="st-key-open_game_"] button {{ opacity: 0; }}
[class*="st-key-gamecard_"]:has(button:focus-visible) .bip-game {{ outline: 2px solid {BRAND};
                                             outline-offset: 2px; }}

/* ---- one game's final score ---- */
.bip-score .day {{ font-size: .8rem; color: {MUTED}; margin-bottom: .6rem; }}
.bip-score .sides {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.2rem; }}
.bip-score .tm {{ display: flex; align-items: center; gap: .3rem; font-weight: 700; color: {INK_2}; }}
.bip-score .sc {{ font-size: 3rem; line-height: 1.15; color: {MUTED};
                  font-variant-numeric: tabular-nums; }}
.bip-score .winner .tm, .bip-score .winner .sc {{ color: {INK}; }}
.bip-score .top {{ font-size: .88rem; color: {INK_2}; }}

/* ---- standings table ---- */
table.bip-table {{ width: 100%; border-collapse: collapse; font-size: .85rem; }}
table.bip-table th {{ text-align: right; color: {MUTED}; font-size: .68rem;
                      text-transform: uppercase; letter-spacing: .06em;
                      padding: .3rem .45rem; border-bottom: 1px solid {BORDER};
                      font-weight: 700; }}
table.bip-table th.lft, table.bip-table td.lft {{ text-align: left; }}
table.bip-table td {{ text-align: right; padding: .42rem .45rem; color: {INK_2};
                      border-bottom: 1px solid {rgba(INK, 0.06)};
                      font-variant-numeric: tabular-nums; }}
table.bip-table tr:last-child td {{ border-bottom: none; }}
/* A team's contracts: up to six seasons across, so it scrolls sideways on a
   phone with the names held in place. */
.bip-books {{ overflow-x: auto; background: {SURFACE}; padding: .4rem .8rem; }}
.bip-books table.bip-table {{ min-width: 640px; font-variant-numeric: tabular-nums; }}
.bip-books td.lft, .bip-books th.lft {{ position: sticky; left: 0; background: {SURFACE};
                                        white-space: nowrap; }}
.bip-books tr.bip-total td {{ border-top: 2px solid {BASELINE}; color: {INK}; font-weight: 700; }}
.bip-opt {{ font-size: .66rem; font-weight: 700; color: {MUTED}; text-decoration: none;
            border: 1px solid {BASELINE}; border-radius: {RADIUS}; padding: 0 .25rem;
            margin-right: .4rem; cursor: help; }}
table.bip-table tr:hover td {{ background: {rgba(INK, 0.035)}; }}
table.bip-table td.tm {{ font-weight: 700; color: {INK}; }}
table.bip-table td.pos {{ color: {GOOD}; font-weight: 700; }}
table.bip-table td.neg {{ color: {CRITICAL}; font-weight: 700; }}
/* lib/tables.py: scroll sideways on a phone instead of squeezing columns */
table.bip-table th, table.bip-table td {{ border-left: none; border-right: none;
                                         border-top: none; }}
table.bip-table, table.bip-table tr {{ border: none; }}
.bip-table-wrap {{ overflow-x: auto; }}
.bip-table-wrap table.bip-table th, .bip-table-wrap table.bip-table td {{ white-space: nowrap; }}
table.bip-table td.name {{ color: {INK}; font-weight: 600; white-space: nowrap; }}
/* the name column stays put while a phone scrolls the stats sideways */
.bip-table-wrap table.bip-table tr > :first-child {{ position: sticky; left: 0;
                                                    background: {SURFACE_2}; }}
table.bip-table td.hi {{ color: {INK}; font-weight: 800; }}
/* lib/tables.py max_height: a long table scrolls in its box, header pinned */
.bip-scroll {{ overflow-y: auto; margin-bottom: .4rem; }}
.bip-scroll table.bip-table th {{ position: sticky; top: 0; z-index: 1; background: {SURFACE_2}; }}
.bip-scroll table.bip-table tr > th:first-child {{ z-index: 2; }}
/* the game log: a game above or below his own season average. "tr td" so
   the row hover, which is as specific and comes first, doesn't wash it out */
table.bip-table tr td.above {{ background: {rgba(GOOD, 0.18)}; color: {INK}; }}
table.bip-table tr td.below {{ background: {rgba(CRITICAL, 0.18)}; color: {INK}; }}
table.bip-table tr.bip-foot td {{ border-top: 1px solid {BORDER}; color: {INK};
                                  font-weight: 700; }}
table.bip-table tr.bip-foot .pct {{ font-size: .68rem; color: {MUTED}; font-weight: 600; }}
/* box score: one team per card, logo and score in the header */
.bip-box-head {{ display: flex; align-items: center; gap: .7rem; margin-bottom: .6rem; }}
.bip-box-head .tm {{ font-size: 1.05rem; font-weight: 800; color: {INK}; }}
.bip-box-head .side {{ font-size: .7rem; color: {MUTED}; text-transform: uppercase;
                       letter-spacing: .08em; font-weight: 700; }}
.bip-box-head .sc {{ margin-left: auto; font-size: 1.6rem; font-weight: 800;
                     color: {INK_2}; font-variant-numeric: tabular-nums; }}
.bip-box-head .sc.winner {{ color: {INK}; }}
.bip-box-dnp {{ font-size: .75rem; color: {MUTED}; margin-top: .55rem; }}

/* ---- Games page (views/games/day.py): the day bar and the calendar ---- */
.bip-day {{ font-family: {DISPLAY_FONT}; font-size: 1.35rem; color: {INK}; text-align: center;
            min-width: 15.5rem; }}  /* the arrows stay put day to day */
.bip-day .now {{ color: {BRAND}; }}
.st-key-games_step [data-testid="stMarkdownContainer"] {{ margin-bottom: 0; }}
/*
   Scoped to the page's keyed containers (Streamlit gives a container with
   key=k the class st-key-k). A day button's label is "23 *12 games*": the
   italic detail follows a middle dot here and drops to a small second line
   on a phone (below). */
.bip-sched-month {{ text-align: center; font-weight: 800; font-size: 1.05rem; color: {INK};
                    min-width: 9.5rem; }}  /* the arrows stay put month to month */
.bip-sched-wd {{ text-align: center; font-size: .68rem; text-transform: uppercase;
                 letter-spacing: .08em; color: {MUTED}; font-weight: 700; }}
.st-key-sched_cal {{ gap: .35rem; }}
.st-key-sched_cal [data-testid="stHorizontalBlock"] {{ gap: .35rem; }}
/* Streamlit pulls a markdown block up by its paragraph margin, which here
   tucked the weekday names under the first week's buttons. */
.st-key-sched_cal [data-testid="stMarkdownContainer"] {{ margin-bottom: 0; }}
.st-key-sched_cal button {{ min-height: 2.9rem; padding: .25rem .45rem; }}
.st-key-sched_cal button p {{ font-size: .85rem; font-variant-numeric: tabular-nums;
                              white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.st-key-sched_cal button em {{ font-style: normal; opacity: .72; }}
.st-key-sched_cal button em::before {{ content: "· "; }}
.bip-sched-head {{ font-size: .68rem; text-transform: uppercase; letter-spacing: .08em;
                   color: {MUTED}; font-weight: 700; margin-bottom: .2rem; }}
.bip-pct {{ display: grid; grid-template-columns: 1fr auto; column-gap: .6rem; row-gap: .3rem;
            align-items: baseline; margin: .55rem 0 .7rem; font-size: .9rem; max-width: 420px; }}
.bip-pct-track {{ grid-column: 1 / -1; }}
.bip-pct-track {{ height: 8px; border-radius: 4px; background: {rgba(INK, 0.10)};
                  position: relative; overflow: hidden; }}
.bip-pct-fill {{ position: absolute; inset: 0 auto 0 0; border-radius: 4px; background: {BRAND}; }}
.bip-pct-mid {{ position: absolute; left: 50%; top: -2px; bottom: -2px; width: 1px;
                background: {rgba(INK, 0.35)}; }}
.bip-pct-num {{ white-space: nowrap; color: {MUTED}; font-size: .82rem; }}
.bip-pct-num b {{ color: {INK}; }}
.bip-pct-raw {{ grid-column: 1 / -1; color: {MUTED}; font-size: .8rem; }}
.st-key-games_flags {{ max-width: 920px; }}
.st-key-games_coming {{ max-width: 760px; }}
.bip-flags td {{ vertical-align: middle; white-space: nowrap; }}
.bip-flags tr.bip-flag-first td {{ border-top: 1px solid {BASELINE}; }}
.bip-flags .bip-flag-game {{ font-weight: 800; color: {INK}; white-space: nowrap; }}
.bip-flags .bip-flag-lg {{ color: {MUTED}; font-size: .78rem; margin-left: .35rem; }}
.bip-flags .bip-flag-gap {{ display: inline-block; margin-left: .4rem; padding: 0 .35rem;
                            border-radius: {RADIUS}; font-size: .78rem; font-weight: 700;
                            color: {HOT}; background: {HOT}{TINT_ALPHA};
                            border: 1px solid {HOT}{TINT_BORDER_ALPHA}; }}

/* ---- Predictions page (views/predictions.py) ----
   One table per day, its date in the first header cell. Fixed column
   widths line the days' tables up under each other; below the min-width
   a phone scrolls the table in its own box (bip-table-wrap), not the page. */
.bip-upcoming, .bip-recent {{ max-width: 620px; }}
.bip-upcoming {{ margin-bottom: .9rem; }}
.bip-upcoming table.bip-table {{ table-layout: fixed; min-width: 26rem; }}
/* These tables fit a phone, so the first column needn't stick (and paint
   its solid backing over the page) */
.bip-upcoming table.bip-table tr > :first-child,
.bip-recent table.bip-table tr > :first-child {{ position: static; background: none; }}
.bip-upcoming table.bip-table th:nth-child(1) {{ width: 6.4rem; color: {INK_2}; }}
.bip-upcoming table.bip-table th:nth-child(3) {{ width: 8.6rem; }}
.bip-upcoming table.bip-table th:nth-child(4) {{ width: 5rem; }}
.bip-upcoming table.bip-table td {{ height: 36px; padding-top: 0; padding-bottom: 0; }}
.bip-upcoming table.bip-table td:nth-child(2) {{ color: {INK_2}; }}
.bip-upcoming table.bip-table td b, .bip-recent table.bip-table td b {{ font-weight: 800; }}
/* matchup.chance_html: "65%" and a thin bar from 50% (empty) to 100% */
.bip-chance {{ display: inline-flex; align-items: center; gap: .55rem; }}
.bip-chance-pct {{ min-width: 2.4rem; text-align: right; color: {INK}; }}
.bip-chance-bar {{ display: inline-block; width: 4.5rem; height: 4px;
                   background: {rgba(INK, 0.10)}; }}
.bip-chance-bar > span {{ display: block; height: 100%; }}
.bip-chance-toss {{ width: 4.5rem; color: {MUTED}; font-size: .75rem; }}

/* ---- Players page search (views/players): the select that finds a player
   is the page's main control, so it is taller and its text larger than a
   default select. Scoped to the keyed container (st-key-players_search).
   Streamlit draws the select as a react-aria combobox, whose box is the
   role="group" element around the input. */
.st-key-players_search [role="group"] {{ min-height: 3rem; }}
.st-key-players_search, .st-key-players_search input {{ font-size: 1.05rem; }}

/* ---- mobile (<= 640px, Streamlit's own column-stacking breakpoint) ----
   Desktop is untouched: these rules only exist on phone-width viewports.
   Streamlit stacks every column full-width there; tile-shaped content
   (KPI tiles, game score cards) reads better two-across. */
@media (max-width: 640px) {{
  .block-container {{ padding-left: .9rem; padding-right: .9rem; padding-top: 4rem;
                      padding-bottom: 16rem; }}
  [data-testid="stMainBlockContainer"]::before {{ display: none; }}
  /* Starting Five's three choices as short rows, so they fit one phone screen. */
  .bip-pick {{ display: flex; align-items: center; gap: .8rem; text-align: left; padding: .6rem .8rem;
               margin-bottom: 0; }}
  .bip-pick-face {{ zoom: .5; flex: none; }}
  .bip-pick-text {{ min-width: 0; }}
  .bip-pick .bip-pc-name {{ font-size: 1.15rem; margin-top: 0; }}
  .bip-pick .bip-pc-meta {{ justify-content: flex-start; margin-top: .15rem; font-size: .82rem; }}
  .bip-pick .bip-credit {{ margin-top: .15rem; }}
  .bip-pick span.bip-credit {{ display: none; }}
  /* a smaller brand, so the app menu (the theme switch) fits beside it */
  header[data-testid="stHeader"] [data-testid="stToolbar"]::before {{
    font-size: 1.05rem; margin: 0 .4rem 0 .5rem; padding-left: 1.75rem; background-size: 1.45rem; }}
  [data-testid="stToolbar"] > div > div:last-child {{ min-width: 0; }}
  div[data-testid="stColumn"]:has(.bip-kpi),
  [class*="st-key-game_grid_"] {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .bip-kpi-value {{ font-size: 1.4rem; }}
  .bip-card {{ padding: .8rem .95rem; }}
  .bip-hero {{ flex-wrap: wrap; padding: 1rem 1.1rem; }}
  .bip-hero-title {{ font-size: 1.45rem; }}
  .bip-hero-spot {{ text-align: left; }}
  .bip-foe {{ flex-wrap: nowrap; }}
  .bip-mates {{ gap: .3rem; justify-content: space-between; }}
  .bip-mate {{ width: 60px; }}
  [data-testid="stMarkdownContainer"] h2 {{ font-size: 1.45rem; }}
  /* Predictions: narrower fixed columns and a shorter bar, so the matchup
     keeps room for "NYK @ BOS" on a 360px screen. */
  .bip-upcoming table.bip-table, .bip-recent table.bip-table {{ font-size: .8rem; }}
  .bip-upcoming table.bip-table th, .bip-upcoming table.bip-table td,
  .bip-recent table.bip-table th, .bip-recent table.bip-table td {{
    padding-left: .3rem; padding-right: .3rem; }}
  .bip-upcoming table.bip-table th, .bip-recent table.bip-table th {{ letter-spacing: .02em; }}
  .bip-recent table.bip-table th, .bip-recent table.bip-table td {{
    padding-left: .22rem; padding-right: .22rem; }}
  .bip-upcoming table.bip-table {{ min-width: 21rem; }}
  .bip-upcoming table.bip-table th:nth-child(1) {{ width: 4.9rem; }}
  .bip-upcoming table.bip-table th:nth-child(3) {{ width: 5.6rem; }}
  .bip-upcoming table.bip-table th:nth-child(4) {{ width: 4.6rem; }}
  .bip-chance {{ gap: .35rem; }}
  .bip-chance-pct {{ min-width: 2.1rem; }}
  .bip-chance-bar, .bip-chance-toss {{ width: 2.5rem; }}
  .bip-chance-toss {{ font-size: .7rem; }}
  /* The calendar: seven narrow day buttons in a row (st.columns wrap=False,
     let shrink past Streamlit's own minimum), the detail a small second line. */
  .st-key-sched_cal [data-testid="stHorizontalBlock"] {{ gap: 3px; }}
  .st-key-sched_cal [data-testid="stColumn"] {{ min-width: 0 !important; }}
  .st-key-sched_cal button {{ min-height: 2.6rem; padding: 2px 1px; }}
  .st-key-sched_cal button p {{ font-size: .78rem; line-height: 1.15; white-space: normal; }}
  .st-key-sched_cal button em {{ display: block; font-size: .56rem; white-space: nowrap;
                                 overflow: hidden; text-overflow: clip; }}
  .st-key-sched_cal button em::before {{ content: none; }}
  .bip-sched-wd {{ font-size: .58rem; letter-spacing: .02em; }}
  /* the day and its arrows take a row of their own, the arrows at its ends */
  [data-testid="stLayoutWrapper"]:has(> .st-key-games_step) {{ flex: 1 0 100% !important; }}
  .st-key-games_step {{ justify-content: space-between; }}
  .bip-day {{ font-size: 1.2rem; min-width: 0; }}
}}
</style>
"""


def inject(st) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def tip(text: str) -> str:
    """A small ⓘ that shows `text` on hover - or on tap/keyboard focus, via
    tabindex, since phones have no hover. Pure CSS (.bip-tip), no script."""
    safe = html.escape(text, quote=True)
    return (
        f'<span class="bip-tip" tabindex="0" role="note" aria-label="{safe}" '
        f'data-tip="{safe}">i</span>'
    )


def card_html(title: str, body_html: str, help: str = "", style: str = "") -> str:
    # `style` is extra inline CSS for the card box (e.g. a highlighted border).
    style_attr = f' style="{style}"' if style else ""
    return (
        f'<div class="bip-card"{style_attr}><h4>{title}{tip(help) if help else ""}'
        f"</h4>{body_html}</div>"
    )


def card(st, title: str, body_html: str, help: str = "") -> None:
    st.markdown(card_html(title, body_html, help), unsafe_allow_html=True)


def kpi(
    label: str, value: str, sub: str = "", accent: str = BRAND, note: str = "", help: str = ""
) -> str:
    # `note` is a short qualifier on the label's own line (keeps the card the
    # same height as its neighbours); `sub` adds a line under the value;
    # `help` adds a hoverable explanation icon after the label.
    note_html = f'<span class="bip-kpi-note">{note}</span>' if note else ""
    sub_html = f'<div class="bip-kpi-sub">{sub}</div>' if sub else ""
    tip_html = tip(help) if help else ""
    return (
        f'<div class="bip-card bip-kpi" style="border-left-color:{accent}">'
        f'<div class="bip-kpi-label"><span>{label}{tip_html}</span>{note_html}</div>'
        f'<div class="bip-kpi-value">{value}</div>{sub_html}</div>'
    )


def rank_badge(i: int) -> str:
    # Every rank gets the same neutral treatment now - no gold/silver/bronze
    # for the top 3, which read as a game-app medal ladder rather than a
    # plain leaderboard position.
    return f'<span class="bip-rank">{i}</span>'


def chip(text: str, color: str = BRAND) -> str:
    return (
        f'<span class="bip-chip" style="background:{rgba(color, 0.15)};'
        f'border-color:{rgba(color, 0.25)};color:{color}">{text}</span>'
    )


def team_band(abbr: str, inner_html: str) -> str:
    """A page header band in the team's colour: strongest at the left edge,
    fading into the card surface."""
    c = team_color(abbr)
    return (
        f'<div class="bip-band" style="border-left-color:{c};'
        f'background:linear-gradient(90deg, {rgba(c, 0.34)}, {rgba(c, 0.10)} 55%, {SURFACE})">'
        f"{inner_html}</div>"
    )
