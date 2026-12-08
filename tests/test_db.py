import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from backend.ingestion.met import extract_met_metadata
from backend.storage import sqlite
from scripts.rebuild_medium_categories import rebuild_copy


def test_insert_embedding_stores_json_vector(tmp_path, monkeypatch):
    database_path = tmp_path / "reference_images.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    assert sqlite.insert_embedding(
        "https://example.com/image.jpg", "example", [1.0, 2.5]
    )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT url, label, source_institution, embedding FROM image_embeddings"
        ).fetchone()

    assert row == (
        "https://example.com/image.jpg",
        "example",
        "Unknown",
        json.dumps([1.0, 2.5]),
    )


def test_init_db_adds_source_institution_and_category_to_existing_images(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "existing.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE images (
                id INTEGER PRIMARY KEY,
                image_url TEXT NOT NULL UNIQUE,
                source_page_url TEXT NOT NULL,
                title TEXT,
                date TEXT,
                source_type TEXT NOT NULL DEFAULT 'unknown',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_checked_at TEXT
            )
            """
        )
        connection.execute(
            "INSERT INTO images (image_url, source_page_url, date) VALUES (?, ?, ?)",
            (
                "https://example.com/existing.jpg",
                "https://example.com",
                "1920–1925",
            ),
        )
        connection.commit()

    sqlite.init_db()

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT source_institution, source_category, "
            "date_start_year, date_end_year FROM images"
        ).fetchone()

    assert row == ("Unknown", "unknown", 1920, 1925)


def test_init_db_backfills_normalized_object_type_and_medium(tmp_path, monkeypatch):
    database_path = tmp_path / "normalized-metadata.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE images (
                id INTEGER PRIMARY KEY,
                image_url TEXT NOT NULL UNIQUE,
                source_page_url TEXT NOT NULL,
                object_name TEXT,
                medium TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO images (image_url, source_page_url, object_name, medium)
            VALUES (?, ?, ?, ?)
            """,
            (
                "https://example.com/existing.jpg",
                "https://example.com",
                "  Painting\t ",
                "  Drawing   on   PAPER ",
            ),
        )
        connection.commit()

    sqlite.init_db()

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT object_name, object_type_normalized,
                   medium, medium_normalized
            FROM images
            """
        ).fetchone()

    assert row == (
        "  Painting\t ",
        "painting",
        "  Drawing   on   PAPER ",
        "drawing on paper",
    )


def test_insert_embedding_stores_normalized_object_type_and_medium(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "normalized-insert.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/image.jpg",
        "Example",
        [1.0],
        object_name="  Painting ",
        medium=" Drawing ",
    )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT object_name, object_type_normalized, medium, medium_normalized
            FROM images
            """
        ).fetchone()

    assert row == ("  Painting ", "painting", " Drawing ", "drawing")


def test_update_image_metadata_refreshes_normalized_object_type_and_medium(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "normalized-update.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    image_url = "https://example.com/image.jpg"
    sqlite.insert_embedding(
        image_url,
        "Example",
        [1.0],
        object_name="Sculpture",
        medium="Clay",
    )
    metadata = extract_met_metadata(
        {
            "primaryImage": image_url,
            "primaryImageSmall": image_url,
            "objectName": "  Painting ",
            "medium": " Drawing ",
        },
        1,
    )
    sqlite.update_image_metadata(
        1, **{key: value for key, value in metadata.items() if key != "image_url"}
    )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT object_name, object_type_normalized, medium, medium_normalized
            FROM images
            """
        ).fetchone()

    assert row == ("Painting", "painting", "Drawing", "drawing")


def test_medium_category_migration_preserves_metadata_and_is_idempotent(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "legacy-medium.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE images (
                id INTEGER PRIMARY KEY,
                image_url TEXT NOT NULL UNIQUE,
                source_page_url TEXT NOT NULL,
                medium TEXT,
                object_name TEXT,
                classification TEXT
            )
            """
        )
        connection.executemany(
            "INSERT INTO images VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, "https://example.com/1", "https://example.com", "Watercolor and gouache", "Drawing", None),
                (2, "https://example.com/2", "https://example.com", "Fiber paper", None, None),
                (3, "https://example.com/3", "https://example.com", None, None, None),
            ],
        )

    sqlite.init_db()
    sqlite.init_db()

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            "SELECT image_id, category FROM image_medium_categories "
            "ORDER BY image_id, category"
        ).fetchall()
        medium = connection.execute("SELECT medium FROM images WHERE id = 1").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO image_medium_categories VALUES (?, ?)", (1, "Unlisted")
            )

    assert rows == [
        (1, "Drawing"),
        (1, "Gouache"),
        (1, "Watercolors"),
        (2, "Other"),
        (3, "Unknown"),
    ]
    assert medium == ("Watercolor and gouache",)


def test_medium_categories_follow_effective_insert_and_metadata_update(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "medium-updates.db")
    sqlite.init_db()
    image_url = "https://example.com/image.jpg"
    sqlite.insert_embedding(image_url, "Example", [1.0], object_name="Painting")
    sqlite.insert_embedding(
        image_url, "Example", [1.0], object_name="Sculpture", medium="Oil on canvas"
    )
    with closing(sqlite.get_connection()) as connection:
        assert [
            row["category"] for row in connection.execute(
                "SELECT category FROM image_medium_categories WHERE image_id = 1"
            )
        ] == ["Oil colors"]

    metadata = extract_met_metadata(
        {
            "primaryImage": image_url,
            "objectName": "Drawing",
            "medium": "Watercolor and gouache",
        },
        1,
    )
    sqlite.update_image_metadata(
        1, **{key: value for key, value in metadata.items() if key != "image_url"}
    )
    with closing(sqlite.get_connection()) as connection:
        categories = {
            row["category"] for row in connection.execute(
                "SELECT category FROM image_medium_categories WHERE image_id = 1"
            )
        }
    assert categories == {"Drawing", "Watercolors", "Gouache"}


def test_medium_category_migration_rolls_back_if_classification_fails(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "failed-medium-migration.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE images (id INTEGER PRIMARY KEY, image_url TEXT NOT NULL UNIQUE, "
            "source_page_url TEXT NOT NULL, medium TEXT)"
        )
        connection.execute(
            "INSERT INTO images VALUES (1, ?, ?, ?)",
            ("https://example.com/1", "https://example.com", "Oil on canvas"),
        )

    def fail_classification(*args):
        raise ValueError("classification failed")

    with monkeypatch.context() as patch:
        patch.setattr(sqlite, "classify_medium", fail_classification)
        with pytest.raises(ValueError, match="classification failed"):
            sqlite.init_db()

    with sqlite3.connect(database_path) as connection:
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'image_medium_categories'"
        ).fetchone() is None
        assert connection.execute("SELECT medium FROM images").fetchone() == ("Oil on canvas",)
    sqlite.init_db()


def test_outdated_medium_categories_require_explicit_rebuild(tmp_path, monkeypatch):
    database_path = tmp_path / "outdated-medium.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)
    sqlite.init_db()
    sqlite.insert_embedding("https://example.com/image.jpg", "Example", [1.0], medium="Bronze")
    with sqlite3.connect(database_path) as connection:
        connection.execute("DROP TABLE image_medium_categories")
        connection.execute(
            "CREATE TABLE image_medium_categories (image_id INTEGER, "
            "category TEXT CHECK (category IN ('Other', 'Unknown')))"
        )
        connection.execute("INSERT INTO image_medium_categories VALUES (1, 'Other')")

    with pytest.raises(ValueError, match="Outdated medium categories"):
        sqlite.init_db()
    with pytest.raises(ValueError, match="Outdated medium categories"):
        sqlite.search_candidate_ids(medium=["Metal"])
    with sqlite3.connect(database_path) as connection:
        assert connection.execute(
            "SELECT image_id, category FROM image_medium_categories"
        ).fetchall() == [(1, "Other")]
        assert connection.execute("SELECT medium FROM images").fetchone() == ("Bronze",)


def test_rebuild_command_preserves_source_and_backs_up_committed_wal_data(
    tmp_path, monkeypatch
):
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    output = tmp_path / "rebuilt.db"
    monkeypatch.setattr(sqlite, "DB_PATH", source)
    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/image.jpg", "Example", [0.1, 0.2],
        medium="Bronze and wood", object_name="Sculpture",
    )
    with closing(sqlite3.connect(source)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("DROP TABLE image_medium_categories")
        connection.execute(
            "CREATE TABLE image_medium_categories (image_id INTEGER, "
            "category TEXT CHECK (category IN ('Other', 'Unknown')))"
        )
        connection.execute("INSERT INTO image_medium_categories VALUES (1, 'Other')")
        connection.commit()
        original_images = connection.execute("SELECT * FROM images").fetchall()
        original_embeddings = connection.execute("SELECT * FROM embeddings").fetchall()

        script = Path(__file__).resolve().parents[1] / "rebuild_medium_categories.py"
        result = subprocess.run(
            [
                sys.executable, str(script), "--source", str(source),
                "--backup", str(backup), "--output", str(output),
            ],
            text=True, capture_output=True, check=True,
        )
        assert "1 images, 3 category rows" in result.stdout
        assert connection.execute(
            "SELECT image_id, category FROM image_medium_categories"
        ).fetchall() == [(1, "Other")]

    for path in (backup, output):
        with sqlite3.connect(path) as connection:
            assert connection.execute("SELECT * FROM images").fetchall() == original_images
            assert connection.execute("SELECT * FROM embeddings").fetchall() == original_embeddings
            categories = connection.execute(
                "SELECT image_id, category FROM image_medium_categories ORDER BY category"
            ).fetchall()
            if path == backup:
                assert categories == [(1, "Other")]
            else:
                assert categories == [(1, "Metal"), (1, "Sculpture"), (1, "Wood")]
                sqlite.validate_medium_category_table(connection)

    monkeypatch.setattr(sqlite, "DB_PATH", output)
    assert sqlite.search_candidate_ids(medium=["Metal"]) == {1}
    assert sqlite.search_candidate_ids(medium=["Wood"]) == {1}

    with pytest.raises(FileExistsError, match="must not already exist"):
        rebuild_copy(source, backup, output)
    with pytest.raises(ValueError, match="must be different paths"):
        rebuild_copy(source, source, tmp_path / "unused.db")
    unused_backup = tmp_path / "unused-backup.db"
    with pytest.raises(FileExistsError, match="must not already exist"):
        rebuild_copy(source, unused_backup, output)
    assert not unused_backup.exists()


def test_rebuild_failure_rolls_back_and_keeps_backup(tmp_path, monkeypatch):
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    output = tmp_path / "rebuilt.db"
    monkeypatch.setattr(sqlite, "DB_PATH", source)
    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/image.jpg", "Example", [1.0], medium="Bronze"
    )
    with sqlite3.connect(source) as connection:
        connection.execute("DROP TABLE image_medium_categories")
        connection.execute(
            "CREATE TABLE image_medium_categories (image_id INTEGER, category TEXT)"
        )
        connection.execute("INSERT INTO image_medium_categories VALUES (1, 'Other')")

    def fail_classification(*args):
        raise ValueError("classification failed")

    monkeypatch.setattr(sqlite, "classify_medium", fail_classification)
    with closing(sqlite3.connect(source)) as connection:
        with pytest.raises(ValueError, match="classification failed"):
            sqlite.rebuild_medium_categories(connection)
        assert connection.execute(
            "SELECT image_id, category FROM image_medium_categories"
        ).fetchone() == (1, "Other")

    with pytest.raises(ValueError, match="classification failed"):
        rebuild_copy(source, backup, output)
    assert backup.exists()
    assert not output.exists()
    for path in (source, backup):
        with sqlite3.connect(path) as connection:
            assert connection.execute(
                "SELECT image_id, category FROM image_medium_categories"
            ).fetchall() == [(1, "Other")]


def test_rebuild_refuses_to_discard_custom_category_schema(tmp_path, monkeypatch):
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    output = tmp_path / "rebuilt.db"
    monkeypatch.setattr(sqlite, "DB_PATH", source)
    sqlite.init_db()
    with sqlite3.connect(source) as connection:
        connection.execute(
            "CREATE INDEX custom_category_index ON image_medium_categories(image_id)"
        )

    with pytest.raises(ValueError, match="custom indexes or triggers"):
        rebuild_copy(source, backup, output)
    assert backup.exists()
    assert not output.exists()
    with sqlite3.connect(backup) as connection:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'custom_category_index'"
        ).fetchone() == ("custom_category_index",)


def test_init_db_backfills_source_category_from_existing_institution(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "existing-institution.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE images (
                id INTEGER PRIMARY KEY,
                image_url TEXT NOT NULL UNIQUE,
                source_page_url TEXT NOT NULL,
                source_institution TEXT NOT NULL DEFAULT 'Unknown'
            )
            """
        )
        connection.executemany(
            "INSERT INTO images (image_url, source_page_url, source_institution) "
            "VALUES (?, ?, ?)",
            [
                ("https://example.com/museum.jpg", "https://museum.example", "Example Museum"),
                ("https://example.com/unknown.jpg", "https://example.com", "Unknown"),
            ],
        )
        connection.commit()

    sqlite.init_db()

    with closing(sqlite3.connect(database_path)) as connection:
        rows = connection.execute(
            "SELECT source_institution, source_category FROM images ORDER BY id"
        ).fetchall()

    assert rows == [("Example Museum", "museum"), ("Unknown", "unknown")]


def test_insert_embedding_stores_source_category(tmp_path, monkeypatch):
    database_path = tmp_path / "source-category.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/reference.jpg",
        "Reference",
        [1.0, 0.0],
        date="c. 1900",
        source_category="reference_website",
    )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT source_category, date_start_year, date_end_year FROM images"
        ).fetchone()
        view_row = connection.execute(
            "SELECT source_category FROM image_embeddings"
        ).fetchone()

    assert row == ("reference_website", 1900, 1900)
    assert view_row == ("reference_website",)


def test_search_candidate_ids_match_category_and_overlapping_dates(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "search-candidates.db")
    sqlite.init_db()
    images = [
        ("museum-range", "museum", "1920–1930", "Painting", "Drawing on paper"),
        ("museum-old", "museum", "1890", "Painting", "Oil on canvas"),
        (
            "reference-range",
            "reference_website",
            "1910",
            "Painting",
            "DRAWING ON PAPER",
        ),
        ("museum-unknown-date", "museum", "n.d.", "Sculpture", None),
    ]
    for title, category, date, object_type, medium in images:
        sqlite.insert_embedding(
            f"https://example.com/{title}",
            title,
            [1.0, 0.0],
            date=date,
            source_category=category,
            object_name=object_type,
            medium=medium,
        )

    with closing(sqlite.get_connection()) as connection:
        expected = {
            row["id"]
            for row in connection.execute(
                "SELECT id FROM images WHERE title = 'museum-range'"
            )
        }
        expected_medium = {
            row["id"]
            for row in connection.execute(
                """
                SELECT image_id AS id FROM image_medium_categories
                WHERE category = 'Drawing'
                """
            )
        }
        expected_multiple_medium = {
            row["id"]
            for row in connection.execute(
                """
                SELECT image_id AS id FROM image_medium_categories
                WHERE category IN ('Drawing', 'Oil colors')
                """
            )
        }
        expected_object_type = {
            row["id"]
            for row in connection.execute(
                "SELECT id FROM images WHERE object_type_normalized = 'painting'"
            )
        }

    assert sqlite.search_candidate_ids(
        source_category="museum", date_from=1900, date_to=1925
    ) == expected
    assert sqlite.search_candidate_ids(source_category="movie_screencaps_website") == set()
    assert sqlite.search_candidate_ids(
        medium=[" \tDRAWING ", "oil colors"]
    ) == expected_multiple_medium
    assert expected_medium <= expected_multiple_medium
    assert sqlite.search_candidate_ids(object_type=["PAINTING"]) == expected_object_type
    assert sqlite.search_candidate_ids(
        source_category="museum",
        date_from=1900,
        date_to=1925,
        medium=["drawing", "oil colors"],
        object_type=["painting"],
    ) == expected


def test_search_candidate_ids_reject_reversed_year_bounds(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "invalid-search-range.db")
    sqlite.init_db()

    with pytest.raises(ValueError, match="date_from must not be later"):
        sqlite.search_candidate_ids(date_from=1925, date_to=1900)


def test_search_candidate_ids_reject_empty_metadata_filters():
    with pytest.raises(ValueError, match="medium must not be empty"):
        sqlite.search_candidate_ids(medium=[" \t "])
    with pytest.raises(ValueError, match="object_type must not be empty"):
        sqlite.search_candidate_ids(object_type=[" "])
    with pytest.raises(ValueError, match="Unknown medium category"):
        sqlite.search_candidate_ids(medium=["oil on canvas"])


def test_init_db_repairs_embedding_dimension_metadata(tmp_path, monkeypatch):
    database_path = tmp_path / "dimensions.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    sqlite.insert_embedding("https://example.com/image.jpg", "image", [1.0, 0.0])

    with closing(sqlite3.connect(database_path)) as connection:
        connection.execute(
            "UPDATE embeddings SET dimensions = 1 "
            "WHERE image_id = (SELECT id FROM images "
            "WHERE image_url = 'https://example.com/image.jpg')"
        )
        connection.commit()

    sqlite.init_db()

    with closing(sqlite3.connect(database_path)) as connection:
        dimensions = connection.execute(
            "SELECT dimensions FROM embeddings"
        ).fetchone()[0]

    assert dimensions == 2


def test_insert_embedding_skips_duplicate_url(tmp_path, monkeypatch):
    database_path = tmp_path / "reference_images.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()

    assert sqlite.insert_embedding("https://example.com/image.jpg", "first", [1.0])
    assert not sqlite.insert_embedding("https://example.com/image.jpg", "second", [0.0])

    with closing(sqlite3.connect(database_path)) as connection:
        rows = connection.execute(
            "SELECT url, label, source_type, embedding FROM image_embeddings"
        ).fetchall()

    assert rows == [
        ("https://example.com/image.jpg", "first", "unknown", "[1.0]")
    ]


def test_insert_embedding_stores_model_metadata(tmp_path, monkeypatch):
    database_path = tmp_path / "reference_images.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    sqlite.insert_embedding(
        "https://example.com/image.jpg",
        "example",
        [1.0, 2.0, 3.0],
        model_name="test-model",
        model_revision="test-revision",
    )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT model_name, model_revision, dimensions "
            "FROM embeddings"
        ).fetchone()

    assert row == ("test-model", "test-revision", 3)


def test_init_db_migrates_legacy_embeddings(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE image_embeddings (
                url TEXT UNIQUE,
                label TEXT,
                source_type TEXT,
                embedding TEXT
            )
            """
        )
        connection.execute(
            "INSERT INTO image_embeddings VALUES (?, ?, ?, ?)",
            (
                "https://example.com/legacy.jpg",
                "Legacy",
                "photo",
                "[1.0, 0.0]",
            ),
        )
        connection.commit()

    sqlite.init_db()

    with closing(sqlite3.connect(database_path)) as connection:
        image = connection.execute(
            "SELECT image_url, title, source_type FROM images"
        ).fetchone()
        embedding = connection.execute(
            "SELECT dimensions, vector FROM embeddings"
        ).fetchone()
        legacy_object = connection.execute(
            "SELECT type FROM sqlite_master WHERE name = 'image_embeddings'"
        ).fetchone()

    assert image == ("https://example.com/legacy.jpg", "Legacy", "photo")
    assert embedding == (2, "[1.0, 0.0]")
    assert legacy_object == ("view",)


def test_existing_embedding_urls_are_model_version_aware(tmp_path, monkeypatch):
    database_path = tmp_path / "model-aware.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()
    url = "https://example.com/image.jpg"
    sqlite.insert_embedding(
        url,
        "example",
        [1.0, 0.0],
        model_name="old-model",
        model_revision="old-revision",
    )

    assert sqlite.existing_embedding_urls(
        [url],
        model_name="current-model",
        model_revision="current-revision",
    ) == set()

    sqlite.insert_embedding(
        url,
        "example",
        [1.0, 0.0],
        model_name="current-model",
        model_revision="current-revision",
    )

    assert sqlite.existing_embedding_urls(
        [url],
        model_name="current-model",
        model_revision="current-revision",
    ) == {url}


def test_existing_embedding_urls_batches_large_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "batch.db")
    sqlite.init_db()
    url = "https://example.com/image.jpg"
    sqlite.insert_embedding(url, "image", [1.0])
    get_connection = sqlite.get_connection

    def limited_connection():
        connection = get_connection()
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 4)
        return connection

    monkeypatch.setattr(sqlite, "get_connection", limited_connection)
    monkeypatch.setattr(sqlite, "SQLITE_VARIABLE_BATCH_SIZE", 2)
    assert sqlite.existing_embedding_urls(
        ["https://example.com/a", "https://example.com/b", url]
    ) == {url}


def test_scrape_progress_defaults_and_updates(tmp_path, monkeypatch):
    database_path = tmp_path / "progress.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()

    assert sqlite.get_scrape_progress("met-all") == 0
    sqlite.set_scrape_progress("met-all", 1000)
    assert sqlite.get_scrape_progress("met-all") == 1000


def test_scrape_progress_persists_random_seed(tmp_path, monkeypatch):
    database_path = tmp_path / "random-progress.db"
    monkeypatch.setattr(sqlite, "DB_PATH", database_path)

    sqlite.init_db()

    first_seed = sqlite.get_or_create_scrape_seed("met-all-random")
    second_seed = sqlite.get_or_create_scrape_seed("met-all-random")

    assert first_seed == second_seed


def test_thumbnail_dimensions_are_cleared_when_url_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "images.db")
    sqlite.init_db()
    full_url = "https://example.com/full"
    thumbnail = "https://example.com/thumb"
    sqlite.insert_embedding(
        full_url, "image", [1.0], thumbnail_url=thumbnail,
        thumbnail_width=300, thumbnail_height=200,
    )

    def update(url):
        metadata = extract_met_metadata(
            {"primaryImage": full_url, "primaryImageSmall": url}, 1
        )
        sqlite.update_image_metadata(
            1, **{key: value for key, value in metadata.items() if key != "image_url"}
        )
        with sqlite.get_connection() as connection:
            row = connection.execute(
                "SELECT thumbnail_width, thumbnail_height FROM images"
            ).fetchone()
        return tuple(row)

    assert update(thumbnail) == (300, 200)
    assert update("https://example.com/new") == (None, None)
