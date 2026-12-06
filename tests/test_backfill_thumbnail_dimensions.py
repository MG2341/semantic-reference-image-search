import sqlite3
import sys

import pytest
import requests
from PIL import Image

from backend.storage import sqlite
from scripts import backfill_thumbnail_dimensions as backfill


def test_backfill_records_orientation_and_reports_failed_or_changed_urls(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "images.db")
    sqlite.init_db()
    for i in range(1, 4):
        sqlite.insert_embedding(
            f"https://example.com/image-{i}", f"Image {i}", [1.0],
        )
    image = Image.new("RGB", (200, 300))
    image.getexif()[274] = 6

    def download(url):
        if url.endswith("image-2"):
            raise requests.RequestException("download failed")
        if url.endswith("image-3"):
            with sqlite.get_connection() as connection:
                connection.execute(
                    "UPDATE images SET thumbnail_url = ? WHERE id = 3",
                    ("https://example.com/changed",),
                )
        return image

    monkeypatch.setattr(backfill, "download_image", download)
    assert backfill.backfill_dimensions(3, 0, 0) == (1, 2, 3)
    with sqlite.get_connection() as connection:
        rows = connection.execute(
            "SELECT thumbnail_width, thumbnail_height FROM images ORDER BY id"
        ).fetchall()
    assert [tuple(row) for row in rows] == [(300, 200), (None, None), (None, None)]


def test_backfill_refuses_a_metadata_only_database(tmp_path, monkeypatch):
    database = tmp_path / "metadata.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE images (id INTEGER PRIMARY KEY)")
    monkeypatch.setattr(sqlite, "DB_PATH", database)
    monkeypatch.setattr(backfill, "SEARCH_SNAPSHOT_DIR", None)
    monkeypatch.setattr(sys, "argv", ["backfill_thumbnail_dimensions"])
    with pytest.raises(SystemExit) as error:
        backfill.main()
    assert error.value.code == 2
    with sqlite3.connect(database) as connection:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(images)")]
    assert columns == ["id"]
