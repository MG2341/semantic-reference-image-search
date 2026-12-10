from __future__ import annotations

import json
import random
import secrets
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from typing import Literal

from backend.config import MODEL_NAME, MODEL_REVISION, SQLITE_DB_PATH
from backend.domain.date_range import parse_artwork_date_range
from backend.domain.medium_categories import (
    MEDIUM_CATEGORIES,
    classify_medium,
    normalize_medium_categories,
)
from backend.domain.metadata_normalization import normalize_filter_value
from backend.domain.models import (
    DEFAULT_SOURCE_CATEGORY,
    DEFAULT_SOURCE_INSTITUTION,
    SourceCategory,
)

DB_PATH = SQLITE_DB_PATH
DEFAULT_SOURCE_TYPE = "unknown"
SQLITE_VARIABLE_BATCH_SIZE = 900
FILTER_SUGGESTION_LIMIT = 20


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def thumbnail_dimensions_sql(connection: sqlite3.Connection) -> str:
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(images)")}
    return ", ".join(
        name if name in columns else f"NULL AS {name}"
        for name in ("thumbnail_width", "thumbnail_height")
    )


def random_image_rows(
    k: int, exclude_ids: set[int], candidate_ids: set[int] | None = None
) -> list[sqlite3.Row]:
    with closing(get_connection()) as connection:
        if candidate_ids is None:
            all_ids = [row["id"] for row in connection.execute("SELECT id FROM images")]
        else:
            all_ids = list(candidate_ids)
        available = [image_id for image_id in all_ids if image_id not in exclude_ids]
        ids = random.sample(available, min(k, len(available)))
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        thumbnail_dimensions = thumbnail_dimensions_sql(connection)
        rows = connection.execute(
            f"""
            SELECT id, title, artist, date, image_url,
                   COALESCE(NULLIF(thumbnail_url, ''), image_url) AS thumbnail_url,
                   {thumbnail_dimensions},
                   source_page_url AS met_page_url, credit_line,
                   source_institution AS museum, object_name, medium, dimensions,
                   height, width, department, classification, culture, period,
                   dynasty, reign, country, accession_number, is_public_domain
            FROM images
            WHERE id IN ({placeholders})
            """,
            ids,
        ).fetchall()
    rows_by_id = {row["id"]: row for row in rows}
    return [rows_by_id[image_id] for image_id in ids]


def search_candidate_ids(
    source_category: SourceCategory | None = None,
    date_from: int | None = None,
    date_to: int | None = None,
    medium: list[str] | None = None,
    object_type: list[str] | None = None,
    source_institution: list[str] | None = None,
) -> set[int] | None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ValueError("date_from must not be later than date_to")
    medium = normalize_medium_categories(medium)
    object_type = _normalize_filter_values(object_type, "object_type")
    if source_institution is not None:
        if any(not value.strip() for value in source_institution):
            raise ValueError("source_institution must not be empty")
        source_institution = list(
            dict.fromkeys(value.strip() for value in source_institution)
        )
        source_institution = source_institution or None
    if all(
        value is None
        for value in (
            source_category, date_from, date_to, medium, object_type, source_institution
        )
    ):
        return None

    conditions = []
    parameters: list[str | int] = []
    if source_category is not None:
        conditions.append("source_category = ?")
        parameters.append(source_category)
    if source_institution is not None:
        conditions.append(
            "COALESCE(NULLIF(TRIM(source_institution), ''), ?) "
            f"IN ({','.join('?' for _ in source_institution)})"
        )
        parameters.extend([DEFAULT_SOURCE_INSTITUTION, *source_institution])
    if date_from is not None or date_to is not None:
        conditions.extend(
            ("date_start_year IS NOT NULL", "date_end_year IS NOT NULL")
        )
        if date_from is not None:
            conditions.append("date_end_year >= ?")
            parameters.append(date_from)
        if date_to is not None:
            conditions.append("date_start_year <= ?")
            parameters.append(date_to)
    if medium is not None:
        conditions.append(
            "EXISTS (SELECT 1 FROM image_medium_categories "
            "WHERE image_id = images.id "
            f"AND category IN ({','.join('?' for _ in medium)}))"
        )
        parameters.extend(medium)
    if object_type is not None:
        conditions.append(
            f"object_type_normalized IN ({','.join('?' for _ in object_type)})"
        )
        parameters.extend(object_type)

    with closing(get_connection()) as connection:
        if medium is not None:
            validate_medium_category_table(connection)
        rows = connection.execute(
            f"SELECT id FROM images WHERE {' AND '.join(conditions)}",
            parameters,
        ).fetchall()
    return {int(row["id"]) for row in rows}


def _normalize_filter_values(values: list[str] | None, name: str) -> list[str] | None:
    if values is None:
        return None
    normalized_values = []
    for value in values:
        normalized = normalize_filter_value(value)
        if normalized is None:
            raise ValueError(f"{name} must not be empty")
        if normalized not in normalized_values:
            normalized_values.append(normalized)
    return normalized_values or None


def _filter_value_columns(field: Literal["medium", "object_type"]) -> tuple[str, str]:
    if field == "medium":
        return "medium_normalized", "medium"
    if field == "object_type":
        return "object_type_normalized", "object_name"
    raise ValueError(f"Unsupported filter field: {field}")


def filter_values(field: Literal["medium", "object_type", "source_institution"]) -> list[str]:
    if field == "medium":
        return list(MEDIUM_CATEGORIES)
    if field == "source_institution":
        with closing(get_connection()) as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT COALESCE(NULLIF(TRIM(source_institution), ''), ?) AS value
                FROM images
                ORDER BY value COLLATE NOCASE
                """,
                (DEFAULT_SOURCE_INSTITUTION,),
            ).fetchall()
        return [str(row["value"]) for row in rows]
    normalized_column, raw_column = _filter_value_columns(field)
    with closing(get_connection()) as connection:
        rows = connection.execute(
            f"""
            SELECT MIN({raw_column}) AS value
            FROM images
            WHERE {normalized_column} IS NOT NULL AND {normalized_column} != ''
            GROUP BY {normalized_column}
            ORDER BY {normalized_column}
            """
        ).fetchall()
    return [str(row["value"]) for row in rows if row["value"]]


def filter_value_suggestions(
    field: Literal["medium", "object_type"],
    prefix: str,
) -> list[str]:
    normalized_column, raw_column = _filter_value_columns(field)
    normalized_prefix = normalize_filter_value(prefix)
    if normalized_prefix is None:
        return []
    if field == "medium":
        return [
            category
            for category in MEDIUM_CATEGORIES
            if category.casefold().startswith(normalized_prefix)
        ][:FILTER_SUGGESTION_LIMIT]
    escaped_prefix = (
        normalized_prefix.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    with closing(get_connection()) as connection:
        rows = connection.execute(
            f"""
            SELECT MIN({raw_column}) AS suggestion
            FROM images
            WHERE {normalized_column} LIKE ? ESCAPE '\\'
            GROUP BY {normalized_column}
            ORDER BY {normalized_column}
            LIMIT ?
            """,
            (f"{escaped_prefix}%", FILTER_SUGGESTION_LIMIT),
        ).fetchall()
    return [str(row["suggestion"]) for row in rows if row["suggestion"]]


def init_db() -> None:
    with closing(get_connection()) as conn:
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name = 'image_medium_categories'"
        ).fetchone():
            validate_medium_category_table(conn)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_url TEXT NOT NULL UNIQUE,
                source_page_url TEXT NOT NULL,
                title TEXT,
                artist TEXT,
                date TEXT,
                date_start_year INTEGER,
                date_end_year INTEGER,
                thumbnail_url TEXT,
                thumbnail_width INTEGER,
                thumbnail_height INTEGER,
                credit_line TEXT,
                object_name TEXT,
                object_type_normalized TEXT,
                medium TEXT,
                medium_normalized TEXT,
                dimensions TEXT,
                height TEXT,
                width TEXT,
                department TEXT,
                classification TEXT,
                culture TEXT,
                period TEXT,
                dynasty TEXT,
                reign TEXT,
                country TEXT,
                accession_number TEXT,
                is_public_domain INTEGER,
                source_type TEXT NOT NULL DEFAULT 'unknown',
                source_category TEXT NOT NULL DEFAULT 'unknown',
                source_institution TEXT NOT NULL DEFAULT 'Unknown',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_checked_at TEXT
            );

            CREATE TABLE IF NOT EXISTS embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
                model_name TEXT NOT NULL,
                model_revision TEXT NOT NULL,
                dimensions INTEGER NOT NULL,
                vector TEXT NOT NULL,
                UNIQUE(image_id, model_name, model_revision)
            );

            CREATE TABLE IF NOT EXISTS scrape_progress (
                source TEXT PRIMARY KEY,
                next_index INTEGER NOT NULL DEFAULT 0,
                random_seed INTEGER
            );

            """
        )
        _ensure_image_columns(conn)
        _ensure_progress_columns(conn)
        _migrate_met_source_urls(conn)
        _repair_embedding_dimensions(conn)
        _migrate_legacy_embeddings(conn)
        _ensure_medium_categories(conn)
        conn.execute("DROP VIEW IF EXISTS image_embeddings")
        conn.execute(
            """
            CREATE VIEW IF NOT EXISTS image_embeddings AS
            SELECT images.image_url AS url,
                   images.title AS label,
                   images.source_type,
                   images.source_institution,
                   embeddings.vector AS embedding,
                   images.source_category
            FROM images
            JOIN embeddings ON embeddings.image_id = images.id
            """
        )
        conn.commit()


def _ensure_medium_categories(conn: sqlite3.Connection) -> None:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("image_medium_categories",),
    ).fetchone()
    if exists:
        validate_medium_category_table(conn)
        return
    conn.execute("SAVEPOINT medium_categories")
    create_medium_category_table(conn)
    conn.executemany(
        "INSERT INTO image_medium_categories (image_id, category) VALUES (?, ?)",
        (
            (image_id, category)
            for image_id, medium, object_name, classification in conn.execute(
                "SELECT id, medium, object_name, classification FROM images"
            )
            for category in classify_medium(medium, object_name, classification)
        ),
    )
    conn.execute("RELEASE SAVEPOINT medium_categories")


def rebuild_medium_categories(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        raise ValueError("Cannot rebuild medium categories inside an existing transaction")
    extra_objects = conn.execute(
        "SELECT name FROM sqlite_master WHERE tbl_name = 'image_medium_categories' "
        "AND ((type = 'index' AND sql IS NOT NULL "
        "AND name != 'idx_image_medium_categories_category') OR type = 'trigger')"
    ).fetchall()
    if extra_objects:
        raise ValueError("Cannot rebuild medium categories with custom indexes or triggers")

    with conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DROP TABLE IF EXISTS image_medium_categories")
        _ensure_medium_categories(conn)
        validate_medium_category_table(conn)
        if conn.execute(
            "SELECT 1 FROM images WHERE NOT EXISTS "
            "(SELECT 1 FROM image_medium_categories WHERE image_id = images.id) LIMIT 1"
        ).fetchone():
            raise ValueError("Rebuilt medium categories do not cover every image")
        if conn.execute("PRAGMA foreign_key_check(image_medium_categories)").fetchone():
            raise ValueError("Rebuilt medium categories contain invalid image references")


def _medium_category_constraint() -> str:
    allowed = ", ".join(
        "'" + category.replace("'", "''") + "'" for category in MEDIUM_CATEGORIES
    )
    return f"CHECK (category IN ({allowed}))"


def validate_medium_category_table(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' "
        "AND name = 'image_medium_categories'"
    ).fetchone()
    if row is None:
        raise ValueError("Missing medium categories; migrate the full database")
    schema = " ".join(row[0].split())
    if _medium_category_constraint() not in schema:
        raise ValueError(
            "Outdated medium categories; explicitly rebuild classifications before use"
        )


def create_medium_category_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE image_medium_categories (
            image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
            category TEXT NOT NULL {_medium_category_constraint()},
            PRIMARY KEY (image_id, category)
        )
        """
    )
    conn.execute(
        "CREATE INDEX idx_image_medium_categories_category "
        "ON image_medium_categories (category, image_id)"
    )


def _sync_image_medium_categories(conn: sqlite3.Connection, image_id: int) -> None:
    row = conn.execute(
        "SELECT medium, object_name, classification FROM images WHERE id = ?",
        (image_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Image {image_id} does not exist")
    categories = classify_medium(row["medium"], row["object_name"], row["classification"])
    conn.execute("DELETE FROM image_medium_categories WHERE image_id = ?", (image_id,))
    conn.executemany(
        "INSERT INTO image_medium_categories (image_id, category) VALUES (?, ?)",
        ((image_id, category) for category in categories),
    )


def get_scrape_progress(source: str) -> int:
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT next_index FROM scrape_progress WHERE source = ?",
            (source,),
        ).fetchone()
    return int(row["next_index"]) if row else 0


def get_or_create_scrape_seed(source: str) -> int:
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT random_seed FROM scrape_progress WHERE source = ?",
            (source,),
        ).fetchone()
        if row and row["random_seed"] is not None:
            return int(row["random_seed"])

        seed = secrets.randbits(63)
        conn.execute(
            """
            INSERT INTO scrape_progress (source, next_index, random_seed)
            VALUES (?, 0, ?)
            ON CONFLICT(source) DO UPDATE SET random_seed = excluded.random_seed
            """,
            (source, seed),
        )
        conn.commit()
        return seed


def set_scrape_progress(source: str, next_index: int) -> None:
    if next_index < 0:
        raise ValueError("next_index cannot be negative")
    with closing(get_connection()) as conn:
        conn.execute(
            """
            INSERT INTO scrape_progress (source, next_index)
            VALUES (?, ?)
            ON CONFLICT(source) DO UPDATE SET next_index = excluded.next_index
            """,
            (source, next_index),
        )
        conn.commit()


def _ensure_progress_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(scrape_progress)").fetchall()
    }
    if "random_seed" not in columns:
        conn.execute("ALTER TABLE scrape_progress ADD COLUMN random_seed INTEGER")


def _ensure_image_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(images)").fetchall()
    }
    missing_date_year_columns = any(
        column not in columns for column in ("date_start_year", "date_end_year")
    )
    missing_normalized_columns = any(
        column not in columns
        for column in ("object_type_normalized", "medium_normalized")
    )
    for column in ("date_start_year", "date_end_year"):
        if column not in columns:
            conn.execute(f"ALTER TABLE images ADD COLUMN {column} INTEGER")
    if "source_institution" not in columns:
        conn.execute(
            "ALTER TABLE images ADD COLUMN source_institution TEXT NOT NULL "
            "DEFAULT 'Unknown'"
        )
    if "source_category" not in columns:
        conn.execute(
            "ALTER TABLE images ADD COLUMN source_category TEXT NOT NULL "
            "DEFAULT 'unknown'"
        )
        conn.execute(
            "UPDATE images SET source_category = 'museum' "
            "WHERE source_institution IS NOT NULL AND source_institution != ?",
            (DEFAULT_SOURCE_INSTITUTION,),
        )
    for column in (
        "artist",
        "date",
        "thumbnail_url",
        "thumbnail_width",
        "thumbnail_height",
        "credit_line",
        "object_name",
        "object_type_normalized",
        "medium",
        "medium_normalized",
        "dimensions",
        "height",
        "width",
        "department",
        "classification",
        "culture",
        "period",
        "dynasty",
        "reign",
        "country",
        "accession_number",
        "is_public_domain",
    ):
        if column not in columns:
            column_type = (
                "INTEGER"
                if column in {"is_public_domain", "thumbnail_width", "thumbnail_height"}
                else "TEXT"
            )
            conn.execute(f"ALTER TABLE images ADD COLUMN {column} {column_type}")
    if missing_normalized_columns:
        rows = conn.execute(
            "SELECT id, object_name, medium FROM images"
        ).fetchall()
        conn.executemany(
            """
            UPDATE images
            SET object_type_normalized = ?, medium_normalized = ?
            WHERE id = ?
            """,
            [
                (
                    normalize_filter_value(row["object_name"]),
                    normalize_filter_value(row["medium"]),
                    row["id"],
                )
                for row in rows
            ],
        )
    if missing_date_year_columns:
        rows = conn.execute(
            "SELECT id, date FROM images WHERE date IS NOT NULL"
        ).fetchall()
        updates = []
        for row in rows:
            start_year, end_year = parse_artwork_date_range(row["date"])
            if start_year is not None and end_year is not None:
                updates.append((start_year, end_year, row["id"]))
        conn.executemany(
            "UPDATE images SET date_start_year = ?, date_end_year = ? WHERE id = ?",
            updates,
        )


def _migrate_met_source_urls(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE images
        SET source_page_url =
            'https://www.metmuseum.org/art/collection/search/' ||
            substr(source_page_url, instr(source_page_url, '/objects/') + 9)
        WHERE source_page_url LIKE
            'https://collectionapi.metmuseum.org/public/collection/v1/objects/%'
        """
    )


def _repair_embedding_dimensions(conn: sqlite3.Connection) -> int:
    repaired = 0
    rows = conn.execute(
        "SELECT id, dimensions, vector FROM embeddings"
    ).fetchall()
    for row in rows:
        try:
            actual_dimensions = len(json.loads(row["vector"]))
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        if row["dimensions"] != actual_dimensions:
            conn.execute(
                "UPDATE embeddings SET dimensions = ? WHERE id = ?",
                (actual_dimensions, row["id"]),
            )
            repaired += 1
    if repaired:
        conn.commit()
    return repaired


def _migrate_legacy_embeddings(conn: sqlite3.Connection) -> None:
    legacy = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name = 'image_embeddings'"
    ).fetchone()
    if legacy is None:
        return

    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(image_embeddings)").fetchall()
    }
    source_type_expression = (
        "source_type" if "source_type" in columns else "'unknown'"
    )
    rows = conn.execute(
        f"SELECT url, label, {source_type_expression} AS source_type, embedding "
        "FROM image_embeddings"
    ).fetchall()
    for row in rows:
        conn.execute(
            """
            INSERT INTO images (image_url, source_page_url, title, source_type)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(image_url) DO NOTHING
            """,
            (
                row["url"],
                row["url"],
                row["label"],
                row["source_type"],
            ),
        )
        image = conn.execute(
            "SELECT id FROM images WHERE image_url = ?", (row["url"],)
        ).fetchone()
        vector = json.loads(row["embedding"])
        conn.execute(
            """
            INSERT INTO embeddings (
                image_id, model_name, model_revision, dimensions, vector
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(image_id, model_name, model_revision) DO NOTHING
            """,
            (
                image["id"],
                MODEL_NAME,
                MODEL_REVISION,
                len(vector),
                row["embedding"],
            ),
        )
    conn.execute("DROP TABLE image_embeddings")


def insert_embedding(
    url: str,
    label: str | None,
    embedding: Sequence[float],
    source_type: str = DEFAULT_SOURCE_TYPE,
    source_page_url: str | None = None,
    source_institution: str = DEFAULT_SOURCE_INSTITUTION,
    model_name: str = MODEL_NAME,
    model_revision: str = MODEL_REVISION,
    artist: str | None = None,
    date: str | None = None,
    thumbnail_url: str | None = None,
    credit_line: str | None = None,
    object_name: str | None = None,
    medium: str | None = None,
    dimensions: str | None = None,
    height: str | None = None,
    width: str | None = None,
    department: str | None = None,
    classification: str | None = None,
    culture: str | None = None,
    period: str | None = None,
    dynasty: str | None = None,
    reign: str | None = None,
    country: str | None = None,
    accession_number: str | None = None,
    is_public_domain: bool | None = None,
    thumbnail_width: int | None = None,
    thumbnail_height: int | None = None,
    source_category: SourceCategory = DEFAULT_SOURCE_CATEGORY,
) -> bool:
    vector = list(embedding)
    date_start_year, date_end_year = parse_artwork_date_range(date)
    with closing(get_connection()) as conn:
        conn.execute(
            """
            INSERT INTO images (
                image_url, source_page_url, title, artist, date,
                date_start_year, date_end_year, thumbnail_url,
                thumbnail_width, thumbnail_height,
                credit_line, object_name, object_type_normalized, medium,
                medium_normalized, dimensions, height, width,
                department, classification, culture, period, dynasty, reign,
                country, accession_number, is_public_domain, source_type,
                source_category, source_institution
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(image_url) DO UPDATE SET
                title = COALESCE(images.title, excluded.title),
                source_page_url = COALESCE(images.source_page_url, excluded.source_page_url),
                artist = COALESCE(images.artist, excluded.artist),
                date = COALESCE(images.date, excluded.date),
                date_start_year = CASE
                    WHEN images.date IS NULL THEN excluded.date_start_year
                    ELSE images.date_start_year
                END,
                date_end_year = CASE
                    WHEN images.date IS NULL THEN excluded.date_end_year
                    ELSE images.date_end_year
                END,
                thumbnail_url = COALESCE(images.thumbnail_url, excluded.thumbnail_url),
                thumbnail_width = CASE
                    WHEN images.thumbnail_url IS NULL OR images.thumbnail_url = excluded.thumbnail_url
                    THEN COALESCE(images.thumbnail_width, excluded.thumbnail_width)
                    ELSE images.thumbnail_width END,
                thumbnail_height = CASE
                    WHEN images.thumbnail_url IS NULL OR images.thumbnail_url = excluded.thumbnail_url
                    THEN COALESCE(images.thumbnail_height, excluded.thumbnail_height)
                    ELSE images.thumbnail_height END,
                credit_line = COALESCE(images.credit_line, excluded.credit_line),
                object_name = COALESCE(images.object_name, excluded.object_name),
                object_type_normalized = CASE
                    WHEN images.object_name IS NULL
                    THEN excluded.object_type_normalized
                    ELSE images.object_type_normalized
                END,
                medium = COALESCE(images.medium, excluded.medium),
                medium_normalized = CASE
                    WHEN images.medium IS NULL
                    THEN excluded.medium_normalized
                    ELSE images.medium_normalized
                END,
                dimensions = COALESCE(images.dimensions, excluded.dimensions),
                height = COALESCE(images.height, excluded.height),
                width = COALESCE(images.width, excluded.width),
                department = COALESCE(images.department, excluded.department),
                classification = COALESCE(images.classification, excluded.classification),
                culture = COALESCE(images.culture, excluded.culture),
                period = COALESCE(images.period, excluded.period),
                dynasty = COALESCE(images.dynasty, excluded.dynasty),
                reign = COALESCE(images.reign, excluded.reign),
                country = COALESCE(images.country, excluded.country),
                accession_number = COALESCE(
                    images.accession_number, excluded.accession_number
                ),
                is_public_domain = COALESCE(
                    images.is_public_domain, excluded.is_public_domain
                ),
                source_category = CASE
                    WHEN images.source_category = 'unknown'
                    THEN excluded.source_category
                    ELSE images.source_category
                END,
                source_institution = COALESCE(
                    images.source_institution, excluded.source_institution
                )
            """,
            (
                url,
                source_page_url or url,
                label,
                artist,
                date,
                date_start_year,
                date_end_year,
                thumbnail_url or url,
                thumbnail_width,
                thumbnail_height,
                credit_line,
                object_name,
                normalize_filter_value(object_name),
                medium,
                normalize_filter_value(medium),
                dimensions,
                height,
                width,
                department,
                classification,
                culture,
                period,
                dynasty,
                reign,
                country,
                accession_number,
                is_public_domain,
                source_type,
                source_category,
                source_institution,
            ),
        )
        image = conn.execute(
            "SELECT id FROM images WHERE image_url = ?", (url,)
        ).fetchone()
        _sync_image_medium_categories(conn, image["id"])
        cursor = conn.execute(
            """
            INSERT INTO embeddings (
                image_id, model_name, model_revision, dimensions, vector
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(image_id, model_name, model_revision) DO NOTHING
            """,
            (
                image["id"],
                model_name,
                model_revision,
                len(vector),
                json.dumps(vector),
            ),
        )
        conn.commit()
        return cursor.rowcount == 1


def existing_embedding_urls(
    urls: Sequence[str],
    model_name: str = MODEL_NAME,
    model_revision: str = MODEL_REVISION,
) -> set[str]:
    if not urls:
        return set()
    existing: set[str] = set()
    with closing(get_connection()) as conn:
        for offset in range(0, len(urls), SQLITE_VARIABLE_BATCH_SIZE):
            batch = urls[offset : offset + SQLITE_VARIABLE_BATCH_SIZE]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"""
                SELECT images.image_url
                FROM images
                JOIN embeddings ON embeddings.image_id = images.id
                WHERE images.image_url IN ({placeholders})
                  AND embeddings.model_name = ?
                  AND embeddings.model_revision = ?
                """,
                (*batch, model_name, model_revision),
            ).fetchall()
            existing.update(row["image_url"] for row in rows)
    return existing


def update_image_metadata(
    image_id: int,
    *,
    source_page_url: str,
    source_institution: str,
    source_category: SourceCategory,
    title: str | None,
    artist: str | None,
    date: str | None,
    thumbnail_url: str | None,
    credit_line: str | None,
    object_name: str | None,
    medium: str | None,
    dimensions: str | None,
    height: str | None,
    width: str | None,
    department: str | None,
    classification: str | None,
    culture: str | None,
    period: str | None,
    dynasty: str | None,
    reign: str | None,
    country: str | None,
    accession_number: str | None,
    is_public_domain: bool | None,
) -> None:
    date_start_year, date_end_year = parse_artwork_date_range(date)
    with closing(get_connection()) as conn:
        cursor = conn.execute(
            """
            UPDATE images
            SET source_page_url = ?,
                source_institution = ?,
                source_category = ?,
                title = ?,
                artist = ?,
                date = ?,
                date_start_year = ?,
                date_end_year = ?,
                thumbnail_width = CASE WHEN thumbnail_url IS NOT ? THEN NULL ELSE thumbnail_width END,
                thumbnail_height = CASE WHEN thumbnail_url IS NOT ? THEN NULL ELSE thumbnail_height END,
                thumbnail_url = ?,
                credit_line = ?,
                object_name = ?,
                object_type_normalized = ?,
                medium = ?,
                medium_normalized = ?,
                dimensions = ?,
                height = ?,
                width = ?,
                department = ?,
                classification = ?,
                culture = ?,
                period = ?,
                dynasty = ?,
                reign = ?,
                country = ?,
                accession_number = ?,
                is_public_domain = ?
            WHERE id = ?
            """,
            (
                source_page_url,
                source_institution,
                source_category,
                title,
                artist,
                date,
                date_start_year,
                date_end_year,
                thumbnail_url,
                thumbnail_url,
                thumbnail_url,
                credit_line,
                object_name,
                normalize_filter_value(object_name),
                medium,
                normalize_filter_value(medium),
                dimensions,
                height,
                width,
                department,
                classification,
                culture,
                period,
                dynasty,
                reign,
                country,
                accession_number,
                is_public_domain,
                image_id,
            ),
        )
        if cursor.rowcount:
            _sync_image_medium_categories(conn, image_id)
        conn.commit()
