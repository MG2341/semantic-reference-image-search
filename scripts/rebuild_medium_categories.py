from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.storage.sqlite import rebuild_medium_categories  # noqa: E402


def _copy_database(source: Path, destination: Path) -> None:
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
        destination.open("xb").close()
        complete = False
        try:
            with closing(sqlite3.connect(destination)) as copy:
                original.backup(copy)
                if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError(f"Database integrity check failed: {destination}")
            complete = True
        finally:
            if not complete:
                destination.unlink()


def rebuild_copy(source: Path, backup: Path, output: Path) -> None:
    source = source.resolve(strict=True)
    backup = backup.resolve()
    output = output.resolve()
    if len({source, backup, output}) != 3:
        raise ValueError("Source, backup and output must be different paths")
    if backup.exists() or output.exists():
        raise FileExistsError("Backup and output paths must not already exist")

    _copy_database(source, backup)
    print(f"Backup created: {backup}", flush=True)
    _copy_database(backup, output)
    complete = False
    try:
        with closing(sqlite3.connect(output)) as connection:
            rebuild_medium_categories(connection)
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError(f"Database integrity check failed: {output}")
            images = connection.execute("SELECT COUNT(*) FROM images").fetchone()[0]
            categories = connection.execute(
                "SELECT COUNT(*) FROM image_medium_categories"
            ).fetchone()[0]
        complete = True
    finally:
        if not complete:
            output.unlink()

    print(f"Rebuilt copy: {output} ({images} images, {categories} category rows)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Back up a database and rebuild medium categories in a new copy."
    )
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rebuild_copy(args.source, args.backup, args.output)


if __name__ == "__main__":
    main()
