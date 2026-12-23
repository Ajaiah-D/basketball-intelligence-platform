"""Player imagery. NBA's CDN hosts headshots keyed by player id; coverage
is complete for modern players and spotty for pre-2000s ones, so every
avatar has an initials fallback rendered in the team color.

Images are fetched server-side and embedded as base64 data URIs: it
sidesteps CDN hotlink/referrer quirks in the browser and the result is
cached by Streamlit for a day."""

from __future__ import annotations

import base64
import hashlib
import html
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from . import theme as T

HEADSHOT_URL = "https://cdn.nba.com/headshots/nba/latest/260x190/{pid}.png"
# Free photos from Wikimedia Commons for players the NBA has none of, with the
# credit each licence asks for (scripts/build_player_photos.py).
PHOTOS_PATH = Path(__file__).resolve().parent.parent / "assets" / "player_photos.csv"
PHOTO_DIR = PHOTOS_PATH.parent / "players"
# What the NBA's CDN serves, with a 200, for a player it has no headshot of.
SILHOUETTE_SHA256 = "b3ebe78bfd1cecb8880e51e6a48c9093c5cfb7065f981826d12fb4c01a1b0965"
LOGO_URL = "https://cdn.nba.com/logos/nba/{tid}/global/L/logo.svg"


def is_silhouette(image: bytes) -> bool:
    return hashlib.sha256(image).hexdigest() == SILHOUETTE_SHA256


@st.cache_data(ttl=86400, show_spinner=False, max_entries=512)
def headshot_data_uri(player_id: int) -> str | None:
    """Base64 data URI for the player's headshot, or None if the CDN
    doesn't have one (cached 24h)."""
    url = HEADSHOT_URL.format(pid=int(player_id))
    try:
        r = requests.get(url, timeout=5)
        if r.status_code != 200 or not r.content or is_silhouette(r.content):
            return _commons_photo(int(player_id))
        b64 = base64.b64encode(r.content).decode()
        return f"data:image/png;base64,{b64}"
    except requests.RequestException:
        return _commons_photo(int(player_id))


def _commons_photo(player_id: int) -> str | None:
    path = PHOTO_DIR / f"{player_id}.webp"
    if not path.is_file():
        return None
    return f"data:image/webp;base64,{base64.b64encode(path.read_bytes()).decode()}"


@st.cache_data(show_spinner=False)
def _credits() -> dict[int, tuple[str, str]]:
    if not PHOTOS_PATH.is_file():
        return {}
    rows = pd.read_csv(PHOTOS_PATH)
    return {
        int(i): (str(credit), str(page))
        for i, credit, page in zip(rows["player_id"], rows["credit"], rows["page_url"], strict=True)
    }


def photo_credit(player_id: int) -> tuple[str, str] | None:
    """(credit, page) of the Commons photo shown for a player, or None when
    his picture is the NBA's."""
    if not (headshot_data_uri(int(player_id)) or "").startswith("data:image/webp"):
        return None
    return _credits().get(int(player_id))


def credit_html(player_id: int) -> str:
    """The small photo credit a Commons licence asks for, or ""."""
    found = photo_credit(player_id)
    if found is None:
        return ""
    credit, page = found
    return (
        f'<a class="bip-credit" href="{html.escape(page)}" target="_blank" '
        f'rel="noopener">Photo: {html.escape(credit)}</a>'
    )


@st.cache_data(ttl=86400, show_spinner=False, max_entries=64)
def team_logo_data_uri(team_id: int, on_dark: bool = False) -> str | None:
    """Base64 data URI for a team's logo SVG, the version drawn for light
    backgrounds or for dark ones, or None (cached 24h)."""
    try:
        r = requests.get(
            (LOGO_ICON_URL if on_dark else LOGO_URL).format(tid=int(team_id)), timeout=5
        )
        if r.status_code != 200 or not r.content:
            return None
        return "data:image/svg+xml;base64," + base64.b64encode(r.content).decode()
    except requests.RequestException:
        return None


def team_logo_html(team_id: int, abbr: str, size: int = 80, color: str = T.BRAND) -> str:
    """Team logo; a team-color disc with the abbreviation if the CDN has none."""
    uri = team_logo_data_uri(team_id)
    if uri:
        dark = team_logo_data_uri(team_id, on_dark=True) or uri
        return (
            f'<span class="bip-logo" style="width:{size}px;height:{size}px;margin-right:0">'
            f'<img class="bip-logo-l" src="{uri}" alt="{abbr}"/>'
            f'<img class="bip-logo-d" src="{dark}" alt=""/></span>'
        )
    return (
        f'<span style="display:inline-flex;width:{size}px;height:{size}px;'
        f"border-radius:50%;border:2px solid {color};background:{T.rgba(color, 0.15)};"
        f"color:{color};align-items:center;justify-content:center;"
        f'font-weight:800;font-size:{size * 0.3:.0f}px">{abbr}</span>'
    )


def avatar_html(player_id: int, name: str, size: int = 72, ring: str = T.BRAND) -> str:
    """Circular headshot with a team-color ring; initials disc fallback."""
    uri = headshot_data_uri(player_id)
    if uri:
        found = photo_credit(player_id)
        note = f' title="Photo: {html.escape(found[0])}"' if found else ""
        return (
            f'<span{note} style="display:inline-block;width:{size}px;height:{size}px;'
            f"border-radius:50%;border:2px solid {ring};overflow:hidden;"
            f'vertical-align:middle;background:{T.AVATAR_BG}">'
            f'<img src="{uri}" alt="" '
            f'style="width:100%;height:100%;object-fit:cover;object-position:top"/>'
            f"</span>"
        )
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    return (
        f'<span style="display:inline-flex;width:{size}px;height:{size}px;'
        f"border-radius:50%;border:2px solid {ring};background:{T.rgba(ring, 0.15)};"
        f"color:{ring};align-items:center;justify-content:center;"
        f'font-weight:800;font-size:{size * 0.34:.0f}px;vertical-align:middle">'
        f"{initials}</span>"
    )


# Small icons (a row's logo, a leader's face) load straight from the NBA's
# CDN in the visitor's browser instead of as data URIs: a page with forty of
# them stays light, and the browser caches each file across pages. Each sits
# on a team-colour disc, so a blocked or missing image still shows the
# team's colour.
# D: the version drawn for dark backgrounds (L is for light ones)
LOGO_ICON_URL = "https://cdn.nba.com/logos/nba/{tid}/global/D/logo.svg"


def _current_ids() -> dict[str, int]:
    from .data import teams as team_data  # data imports nothing from media

    try:
        return team_data.current_team_ids()
    except Exception:  # an old warehouse without the standings mart
        return {}


def logo_icon(abbr: str, size: int = 18) -> str:
    """The team's logo as a small inline icon, or its colour dot for a code
    with no current logo (a relocated or renamed team's old code)."""
    tid = _current_ids().get(abbr)
    if tid is None:
        return T.team_dot(abbr, max(9, size // 2))
    return (
        f'<span class="bip-logo" style="width:{size}px;height:{size}px">'
        f'<span class="bip-logo-l" style="background-image:url(\'{LOGO_URL.format(tid=tid)}\')">'
        f'</span><span class="bip-logo-d" '
        f"style=\"background-image:url('{LOGO_ICON_URL.format(tid=tid)}')\"></span></span>"
    )


def face_icon(player_id: int, abbr: str, size: int = 44) -> str:
    """A player's headshot in a circle ringed in his team's colour."""
    color = T.team_color(abbr)
    url = HEADSHOT_URL.format(pid=int(player_id))
    return (
        f'<span class="bip-face" style="width:{size}px;height:{size}px;'
        f"border-color:{color};background-color:{T.rgba(color, 0.18)};"
        f"background-image:url('{url}')\"></span>"
    )
