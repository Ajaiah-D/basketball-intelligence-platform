"""Moving between pages from inside one.

app.py builds every st.Page and registers it here by name, so a view can
switch to another page (nav.go("players")) without importing app.py, which
is the script Streamlit runs and not a module to import.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from .state import GAMES_FROM_KEY

_PAGES: dict[str, Any] = {}

# The game to show, in the game page's web address: /game?id=0022600371.
GAME_PARAM = "id"


def register(name: str, page: Any) -> None:
    """Make `page` (an st.Page) reachable as nav.go(name)."""
    _PAGES[name] = page


def go(name: str, **query: str) -> None:
    """Switch to the page registered as `name`, with `query` in its web
    address. Raises KeyError for a name
    app.py never registered (a view rendered on its own, as in a test)."""
    if name not in _PAGES:
        raise KeyError(f"no page registered as {name!r}; app.py registers them")
    if query:
        st.switch_page(_PAGES[name], query_params=query)
    st.switch_page(_PAGES[name])


def open_game(game_id: str, label: str, page: str, **query: str) -> None:
    """Show one game on its own page. Its Back button reads "Back to `label`"
    and returns to `page` with `query` in the address."""
    st.session_state[GAMES_FROM_KEY] = {"label": label, "page": page, "query": query}
    go("game", **{GAME_PARAM: game_id})
