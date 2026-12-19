"""The release stamp and the server settings the live app depends on."""

import tomllib

from scripts import stamp_release


def test_the_stamp_matches_the_app_code():
    """A code change must touch config.toml, or Streamlit Cloud may keep
    running the old code."""
    assert stamp_release.stamped() == stamp_release.fingerprint(), (
        "App code changed: run `python scripts/stamp_release.py` and commit config.toml."
    )


def test_the_file_watcher_is_off():
    """On a change it unloads every module while other visitors' pages are
    importing them, which gave the live app import errors on 2026-12-18."""
    config = tomllib.loads(stamp_release.CONFIG.read_text(encoding="utf-8"))
    assert config["server"]["fileWatcherType"] == "none"


def test_the_light_theme_sets_no_base():
    """Streamlit only accepts `base` in [theme] itself."""
    config = tomllib.loads(stamp_release.CONFIG.read_text(encoding="utf-8"))
    assert "base" not in config["theme"]["light"]
