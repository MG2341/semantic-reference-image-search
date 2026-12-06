import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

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
