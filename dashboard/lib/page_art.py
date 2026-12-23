"""The site's logo and line drawings, as CSS url() values theme.CSS uses.

The drawings are masks: only their shape matters, and the stylesheet fills
them with a colour that follows the visitor's theme.
"""

from __future__ import annotations

import base64
from pathlib import Path
from urllib.parse import quote

# The media brand's logo, on a clear background with its own dark outline, so
# one file works on both themes.
LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
LOGO = f'url("data:image/png;base64,{base64.b64encode(LOGO_PATH.read_bytes()).decode()}")'


def _lines(body: str, width: int, height: int) -> str:
    svg = (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
        f"viewBox='0 0 {width} {height}'>"
        f"<g fill='none' stroke='#000' stroke-width='2.5'>{body}</g></svg>"
    )
    return f'url("data:image/svg+xml,{quote(svg)}")'


# The centre circle, hanging from the top bar as if it were the halfway line.
CENTRE_CIRCLE = _lines(
    "<circle cx='160' cy='0' r='150'/><circle cx='160' cy='0' r='48'/>", 320, 160
)
# Half a soccer pitch that becomes half a basketball court.
PITCH_TO_COURT = _lines(
    "<rect x='20' y='20' width='1160' height='600'/><path d='M600 20V620'/>"
    "<circle cx='600' cy='320' r='95'/>"
    "<path d='M20 130H220V510H20M20 230H90V410H20M220 250a95 95 0 0 1 0 140'/>"
    "<path d='M1180 50H1050A285 285 0 0 0 1050 590H1180'/>"
    "<path d='M1180 230H960V410H1180'/><circle cx='960' cy='320' r='90'/>",
    1200,
    640,
)
