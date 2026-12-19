"""Write a fingerprint of the app's code into .streamlit/config.toml.

Streamlit Community Cloud restarts the app when a push changes config.toml;
a push that doesn't can leave the old code running until someone reboots it.
Stamping makes every code change touch config.toml too. Run it after editing
the app, before committing (tests/test_release_stamp.py fails until you do):

    python scripts/stamp_release.py
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".streamlit" / "config.toml"
STAMP = re.compile(r"^# App code: \w+$", re.MULTILINE)


def app_files() -> list[Path]:
    """What the running app loads: its Python, and the seed core.teams reads."""
    code = [p for folder in ("core", "dashboard") for p in (ROOT / folder).rglob("*.py")]
    seed = ROOT / "dbt" / "basketball_intelligence" / "seeds" / "team_codes.csv"
    return sorted([*code, seed], key=lambda p: p.relative_to(ROOT).as_posix())


def fingerprint() -> str:
    """The same on Windows and Linux: line endings don't count."""
    digest = hashlib.sha256()
    for path in app_files():
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def stamped() -> str | None:
    """The fingerprint config.toml holds now."""
    found = STAMP.search(CONFIG.read_text(encoding="utf-8"))
    return found.group(0).rsplit(" ", 1)[1] if found else None


def main() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    new, count = STAMP.subn(f"# App code: {fingerprint()}", text)
    if count != 1:
        raise SystemExit(f"Expected one '# App code:' line in {CONFIG}, found {count}.")
    CONFIG.write_text(new, encoding="utf-8", newline="\n")
    print(f"Stamped {fingerprint()}")


if __name__ == "__main__":
    main()
