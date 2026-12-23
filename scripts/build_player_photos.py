"""Find free photos for players the NBA has no headshot for.

The NBA's CDN answers with the same grey silhouette for about a third of the
older players the Arcade shows. This looks those players up on Wikidata by
their NBA id, takes the photo Wikimedia Commons holds, and writes

    dashboard/assets/player_photos.csv - player_id, player, photo_url, page_url
        (its Commons page), credit ("Author, licence")
    dashboard/assets/players/{player_id}.webp - a small square copy

The copies ship with the app because Commons limits how fast one address may
fetch, and a busy page would hit that. They are downloaded one at a time, and
ones already here are kept, so a stopped run can simply be started again.

The photo Wikidata names is often from years after a career. Where Commons also
has one in uniform, dashboard/assets/uniform_photos.csv names it instead:
player_id, player, title, and the square to cut (left, top, size, as shares of
the width, height and width). Those are picked by eye.

Everything on Commons is free to reuse with credit, so the credit and page
travel with each photo and the site shows them. Run it by hand, now and then:

    python scripts/build_player_photos.py
"""

from __future__ import annotations

import html
import io
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

import duckdb
import pandas as pd
import requests
from PIL import Image, ImageOps

# Run as `python scripts/build_player_photos.py`, so the repo root is not on the path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import paths
from dashboard.lib.media import HEADSHOT_URL, PHOTO_DIR, PHOTOS_PATH, is_silhouette

AGENT = {"User-Agent": "basketball-stats-hobby-app/1.0"}
UNIFORMS_PATH = PHOTOS_PATH.with_name("uniform_photos.csv")
SPARQL = """
SELECT ?id ?img WHERE { ?p wdt:P3647 ?id . ?p wdt:P18 ?img . }
"""
BATCH = 50  # titles per Commons request, its limit
WIDTH = 330
SIZE = 200
# Looked at by eye and left out: a jersey, a crowd, distant action or a face cut
# off. These players get their initials instead. Look at new photos too.
UNUSABLE = {
    65,
    80,
    182,
    198,
    270,
    273,
    390,
    433,
    767,
    892,
    902,
    911,
    930,
    940,
    961,
    1509,
    1908,
    1928,
    2046,
    2198,
    2457,
    2562,
    76019,
    76631,
    76736,
    76874,
    76881,
    77097,
    77134,
    77160,
    77239,
    77290,
    77438,
    77487,
    77993,
    78047,
    78326,
}


def players() -> pd.DataFrame:
    """Everyone the Arcade can show."""
    with duckdb.connect(str(paths.warehouse_path()), read_only=True) as con:
        return con.execute(
            """
            select player_id, any_value(player) as player from (
                select player_id, player_name as player from main_marts.mart_player_season
                where games_played >= 50 and points_per_game >= 14
                union all
                select player_id, player from main.player_impact where gp >= 50 and ppg >= 8
            ) group by player_id order by player_id
            """
        ).df()


def lacks_headshot(player_id: int) -> bool:
    r = requests.get(HEADSHOT_URL.format(pid=player_id), timeout=20)
    return r.status_code != 200 or is_silhouette(r.content)


def _plain(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value))).strip()


def commons_photos(titles: list[str]) -> dict[str, dict]:
    """Commons file title -> its small copy, page and credit."""
    out: dict[str, dict] = {}
    for start in range(0, len(titles), BATCH):
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": str(WIDTH),
                "titles": "|".join(titles[start : start + BATCH]),
            },
            headers=AGENT,
            timeout=60,
        )
        r.raise_for_status()
        for page in r.json()["query"]["pages"].values():
            info = (page.get("imageinfo") or [None])[0]
            if not info:
                continue
            meta = info["extmetadata"]
            author = _plain(meta.get("Artist", {}).get("value", "")) or "Unknown author"
            licence = _plain(meta.get("LicenseShortName", {}).get("value", ""))
            if not licence:
                continue  # nothing to credit it under
            out[page["title"]] = {
                "photo_url": info["thumburl"].split("?", 1)[0],
                "page_url": info["descriptionurl"],
                "credit": f"{author[:60]}, {licence}",
            }
        time.sleep(1)
    return out


def download(rows: pd.DataFrame) -> None:
    """The small square copies, cut from the top of each photo: heads are
    nearly always there, whether it is a portrait or a full-length shot."""
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    cuts = pd.read_csv(UNIFORMS_PATH).set_index("player_id")
    for row in rows.itertuples():
        path = PHOTO_DIR / f"{row.player_id}.webp"
        if path.exists():
            continue
        for attempt in range(5):
            r = requests.get(str(row.photo_url), headers=AGENT, timeout=30)
            if r.status_code == 200:
                photo = Image.open(io.BytesIO(r.content)).convert("RGB")
                if row.player_id in cuts.index:
                    cut = cuts.loc[[row.player_id]].iloc[0]
                    left, side = cut["left"] * photo.width, cut["size"] * photo.width
                    top = cut["top"] * photo.height
                    photo = photo.crop((int(left), int(top), int(left + side), int(top + side)))
                square = ImageOps.fit(photo, (SIZE, SIZE), centering=(0.5, 0.08))
                square.save(path, quality=80)
                break
            time.sleep(int(r.headers.get("Retry-After", 0) or 0) or 5 * (attempt + 1))
        else:
            print(f"Skipped {row.player}: the photo would not download")
        time.sleep(0.6)


def main() -> None:
    if "--download-only" in sys.argv:
        download(pd.read_csv(PHOTOS_PATH))
        return
    pool = players()
    with ThreadPoolExecutor(10) as threads:
        lacking = list(threads.map(lacks_headshot, [int(i) for i in pool["player_id"]]))
    missing = pool[lacking]
    r = requests.get(
        "https://query.wikidata.org/sparql",
        params={"query": SPARQL, "format": "json"},
        headers=AGENT,
        timeout=60,
    )
    r.raise_for_status()
    titles: dict[int, str] = {}
    for row in r.json()["results"]["bindings"]:
        if row["id"]["value"].isdigit():
            name = unquote(row["img"]["value"].rsplit("/", 1)[1]).replace("_", " ")
            titles.setdefault(int(row["id"]["value"]), f"File:{name}")
    wanted = {
        int(i): titles[int(i)] for i in missing["player_id"] if int(i) in titles.keys() - UNUSABLE
    }
    uniforms = pd.read_csv(UNIFORMS_PATH)
    lacking_ids = set(missing["player_id"])
    wanted |= {
        int(pid): str(title)
        for pid, title in zip(uniforms["player_id"], uniforms["title"], strict=True)
        if pid in lacking_ids
    }
    photos = commons_photos(sorted(set(wanted.values())))
    names = dict(zip(missing["player_id"], missing["player"], strict=True))
    rows = [
        {"player_id": pid, "player": names[pid], **photos[title]}
        for pid, title in sorted(wanted.items())
        if title in photos
    ]
    table = pd.DataFrame(rows)
    table.to_csv(PHOTOS_PATH, index=False, lineterminator="\n")
    download(table)
    print(f"{len(pool)} players, {len(missing)} without a headshot, {len(rows)} photos written")


if __name__ == "__main__":
    main()
