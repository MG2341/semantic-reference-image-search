import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from backend.search import search_snapshot
from backend.search.search_snapshot import load_snapshot
from backend.storage import sqlite

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "script",
    [ROOT / "prepare_search_snapshot.py", ROOT / "scripts" / "prepare_search_snapshot.py"],
)
def test_snapshot_cli_builds_snapshot_from_another_directory(script, tmp_path, monkeypatch):
    database = tmp_path / "source.db"
    output = tmp_path / "snapshot"
    monkeypatch.setattr(sqlite, "DB_PATH", database)
    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/image.jpg",
        "image",
        [1.0, 0.0],
        date="1920–1925",
        source_category="reference_website",
        medium="Watercolor and gouache",
    )

    subprocess.run(
        [sys.executable, str(script), "--database", str(database), "--output", str(output)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )

    index = load_snapshot(output)
    assert index[2].ids.tolist() == [1]
    with sqlite3.connect(output / "metadata.sqlite3") as connection:
        assert connection.execute(
            "SELECT source_category, date_start_year, date_end_year FROM images"
        ).fetchone() == ("reference_website", 1920, 1925)
        assert {
            row[0] for row in connection.execute(
                "SELECT category FROM image_medium_categories WHERE image_id = 1"
            )
        } == {"Watercolors", "Gouache"}


@pytest.mark.parametrize("breakage", ["missing table", "missing rows", "outdated schema"])
def test_snapshot_rejects_unmigrated_database(tmp_path, monkeypatch, breakage):
    database = tmp_path / "source.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database)
    sqlite.init_db()
    sqlite.insert_embedding("https://example.com/image.jpg", "image", [1.0, 0.0])
    with sqlite.get_connection() as connection:
        if breakage == "missing table":
            connection.execute("DROP TABLE image_medium_categories")
        elif breakage == "missing rows":
            connection.execute("DELETE FROM image_medium_categories")
        else:
            connection.execute("DROP TABLE image_medium_categories")
            connection.execute(
                "CREATE TABLE image_medium_categories (image_id INTEGER, "
                "category TEXT CHECK (category IN ('Other', 'Unknown')))"
            )
            connection.execute("INSERT INTO image_medium_categories VALUES (1, 'Unknown')")
    with pytest.raises(ValueError, match="medium categories"):
        search_snapshot.create_snapshot(database, tmp_path / "snapshot")


@pytest.mark.parametrize("breakage", ["missing table", "missing rows", "outdated schema"])
def test_snapshot_load_rejects_missing_medium_categories(tmp_path, monkeypatch, breakage):
    database = tmp_path / "source.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database)
    sqlite.init_db()
    sqlite.insert_embedding("https://example.com/image.jpg", "image", [1.0, 0.0])
    directory = tmp_path / "snapshot"
    search_snapshot.create_snapshot(database, directory)
    metadata = directory / "metadata.sqlite3"
    with sqlite3.connect(metadata) as connection:
        if breakage == "missing table":
            connection.execute("DROP TABLE image_medium_categories")
        elif breakage == "missing rows":
            connection.execute("DELETE FROM image_medium_categories")
        else:
            connection.execute("DROP TABLE image_medium_categories")
            connection.execute(
                "CREATE TABLE image_medium_categories (image_id INTEGER, "
                "category TEXT CHECK (category IN ('Other', 'Unknown')))"
            )
            connection.execute("INSERT INTO image_medium_categories VALUES (1, 'Unknown')")
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["metadata_sha256"] = search_snapshot._sha256(metadata)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="medium categories"):
        load_snapshot(directory)
