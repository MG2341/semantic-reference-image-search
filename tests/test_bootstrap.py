import pytest

from app import bootstrap


def test_initialize_database_uses_local_database(monkeypatch):
    calls = []
    monkeypatch.setattr(bootstrap, "SEARCH_SNAPSHOT_DIR", None)
    monkeypatch.setattr(bootstrap, "init_db", lambda: calls.append("init"))

    bootstrap.initialize_database()

    assert calls == ["init"]


def test_snapshot_mode_does_not_initialize(monkeypatch):
    monkeypatch.setattr(bootstrap, "SEARCH_SNAPSHOT_DIR", "/snapshot")
    monkeypatch.setattr(
        bootstrap, "init_db",
        lambda: pytest.fail("Snapshot mode must not initialize the database"),
    )
    bootstrap.initialize_database()
