from pathlib import Path

import pytest

from app import bootstrap


def test_initialize_database_downloads_configured_gcs_database(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "mounted" / "reference_images.db"
    calls = []

    class Blob:
        def download_to_filename(self, filename):
            Path(filename).write_bytes(b"database")
            calls.append(("download", filename))

    class Bucket:
        def blob(self, object_name):
            assert object_name == "reference_images.db"
            return Blob()

    class Client:
        def bucket(self, bucket_name):
            assert bucket_name == "art-database"
            return Bucket()

    from google.cloud import storage

    monkeypatch.setattr(bootstrap, "GCS_DATABASE_BUCKET", "art-database")
    monkeypatch.setattr(
        bootstrap, "GCS_DATABASE_OBJECT", "reference_images.db"
    )
    monkeypatch.setattr(bootstrap, "SQLITE_DB_PATH", database_path)
    monkeypatch.setattr(storage, "Client", Client)

    def initialize():
        assert database_path.read_bytes() == b"database"
        calls.append(("initialize",))

    monkeypatch.setattr(bootstrap, "init_db", initialize)

    bootstrap.initialize_database()

    assert calls == [
        ("download", str(database_path)),
        ("initialize",),
    ]


def test_initialize_database_requires_both_gcs_settings(monkeypatch):
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_BUCKET", "art-database")
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_OBJECT", None)
    monkeypatch.setattr(
        bootstrap,
        "init_db",
        lambda: pytest.fail("Database initialization should not run"),
    )

    with pytest.raises(RuntimeError, match="Set both GCS_DATABASE_BUCKET"):
        bootstrap.initialize_database()


def test_initialize_database_uses_local_database_without_gcs(monkeypatch):
    calls = []
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_BUCKET", None)
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_OBJECT", None)
    monkeypatch.setattr(bootstrap, "init_db", lambda: calls.append("init"))

    bootstrap.initialize_database()

    assert calls == ["init"]


def test_snapshot_mode_does_not_download_or_initialize(monkeypatch):
    monkeypatch.setattr(bootstrap, "SEARCH_SNAPSHOT_DIR", "/snapshot")
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_BUCKET", "old-bucket")
    monkeypatch.setattr(bootstrap, "GCS_DATABASE_OBJECT", "old.db")
    monkeypatch.setattr(
        bootstrap, "_download_database_from_gcs",
        lambda: pytest.fail("Snapshot mode must not download the database"),
    )
    monkeypatch.setattr(
        bootstrap, "init_db",
        lambda: pytest.fail("Snapshot mode must not initialize the database"),
    )
    bootstrap.initialize_database()
