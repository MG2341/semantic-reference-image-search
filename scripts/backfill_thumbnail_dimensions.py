from __future__ import annotations

import argparse
import math
import time
from contextlib import closing

import requests
from PIL import Image, ImageOps

from backend.config import SEARCH_SNAPSHOT_DIR
from backend.ingestion.downloader import download_image
from backend.storage import sqlite


def backfill_dimensions(max_images: int, after_id: int, delay: float) -> tuple[int, int, int]:
    with closing(sqlite.get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT id, COALESCE(NULLIF(thumbnail_url, ''), image_url) AS url
            FROM images
            WHERE id > ?
              AND (thumbnail_width IS NULL OR thumbnail_width <= 0
                   OR thumbnail_height IS NULL OR thumbnail_height <= 0)
            ORDER BY id
            LIMIT ?
            """,
            (after_id, max_images),
        ).fetchall()

    updated = 0
    skipped = 0
    last_id = after_id
    for index, row in enumerate(rows):
        last_id = row["id"]
        try:
            image = download_image(row["url"])
            width, height = ImageOps.exif_transpose(image).size
            with closing(sqlite.get_connection()) as connection:
                cursor = connection.execute(
                    """
                    UPDATE images SET thumbnail_width = ?, thumbnail_height = ?
                    WHERE id = ?
                      AND COALESCE(NULLIF(thumbnail_url, ''), image_url) = ?
                      AND (thumbnail_width IS NULL OR thumbnail_width <= 0
                           OR thumbnail_height IS NULL OR thumbnail_height <= 0)
                    """,
                    (width, height, row["id"], row["url"]),
                )
                connection.commit()
            if cursor.rowcount:
                updated += 1
            else:
                skipped += 1
                print(f"Skipped image {last_id}: thumbnail or dimensions changed", flush=True)
        except (requests.RequestException, OSError, ValueError, Image.DecompressionBombError) as error:
            skipped += 1
            print(f"Skipped image {last_id}: {error}", flush=True)
        if index + 1 < len(rows):
            time.sleep(delay)
    return updated, skipped, last_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill actual thumbnail pixel dimensions.")
    parser.add_argument("--max-images", type=int, default=100)
    parser.add_argument("--after-id", type=int, default=0)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args()
    if args.max_images < 1:
        parser.error("--max-images must be at least 1")
    if args.after_id < 0:
        parser.error("--after-id cannot be negative")
    if not math.isfinite(args.delay) or args.delay < 0:
        parser.error("--delay must be a finite non-negative number")
    if SEARCH_SNAPSHOT_DIR:
        parser.error("backfill requires the full database, not snapshot mode")
    if not sqlite.DB_PATH.is_file():
        parser.error(f"full database not found: {sqlite.DB_PATH}")

    with closing(sqlite.get_connection()) as connection:
        tables = {
            row["name"] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if not {"images", "embeddings"} <= tables:
            parser.error("database must contain the full images and embeddings tables")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(images)")}
        for column in ("thumbnail_width", "thumbnail_height"):
            if column not in columns:
                connection.execute(f"ALTER TABLE images ADD COLUMN {column} INTEGER")
        connection.commit()
    updated, skipped, last_id = backfill_dimensions(args.max_images, args.after_id, args.delay)
    print(f"Updated {updated}; skipped {skipped}; last ID {last_id}.", flush=True)
    if skipped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
