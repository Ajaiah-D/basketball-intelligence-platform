"""Commons photos for players the NBA only has a silhouette of."""

import base64
from urllib.parse import unquote

import pandas as pd

from dashboard.lib import media


def test_every_photo_has_a_credit_and_a_page():
    rows = pd.read_csv(media.PHOTOS_PATH).set_index("player_id")
    photos = {int(p.stem) for p in media.PHOTO_DIR.glob("*.webp")}
    assert photos and photos <= set(rows.index)
    assert rows["credit"].str.contains(", ").all()
    assert rows["page_url"].str.startswith("https://commons.wikimedia.org/").all()


class _Answer:
    status_code = 200
    content = b"grey silhouette"


def test_the_nbas_silhouette_gives_way_to_the_commons_photo(monkeypatch):
    pid = int(next(media.PHOTO_DIR.glob("*.webp")).stem)
    monkeypatch.setattr(media.requests, "get", lambda *a, **k: _Answer())
    monkeypatch.setattr(media, "is_silhouette", lambda image: True)
    media.headshot_data_uri.clear()
    uri = media.headshot_data_uri(pid)
    assert uri is not None and uri.startswith("data:image/webp;base64,")
    assert base64.b64decode(uri.split(",", 1)[1]) == (media.PHOTO_DIR / f"{pid}.webp").read_bytes()
    assert "Photo: " in media.credit_html(pid)
    # Nobody's silhouette is shown: without a photo he gets his initials.
    assert media.headshot_data_uri(-1) is None and media.credit_html(-1) == ""
    media.headshot_data_uri.clear()


def test_every_uniform_photo_is_the_one_shipped():
    uniforms = pd.read_csv(media.PHOTOS_PATH.with_name("uniform_photos.csv")).set_index("player_id")
    pages = pd.read_csv(media.PHOTOS_PATH).set_index("player_id")["page_url"]
    assert uniforms.index.is_unique and set(uniforms.index) <= set(pages.index)
    for pid, title in uniforms["title"].items():
        assert unquote(pages[pid]).endswith(title.replace(" ", "_"))
