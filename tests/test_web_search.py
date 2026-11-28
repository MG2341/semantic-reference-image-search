import pytest

from app import search_snapshot
from app.db import sqlite
from app.web_search import load_search_index, search_index


@pytest.fixture
def search_database(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "search.db")
    sqlite.init_db()


def test_numpy_search_matches_existing_search_and_loads_snapshot(search_database):
    for name, vector in [
        ("close", [3.0, 0.0]),
        ("tie", [2.0, 0.0]),
        ("far", [0.0, 2.0]),
        ("zero", [0.0, 0.0]),
    ]:
        sqlite.insert_embedding(
            url=f"https://example.com/{name}",
            label=name,
            embedding=vector,
        )
    index = load_search_index()
    expected = sqlite.search_embeddings([1.0, 0.2], 3)
    actual = search_index([1.0, 0.2], 3, index)
    assert [match.title for match in actual] == [match.title for match in expected]
    assert [match.score for match in actual] == pytest.approx(
        [match.score for match in expected], abs=1e-6
    )
    assert [match.title for match in actual] == ["close", "tie", "far"]

    sqlite.insert_embedding(
        url="https://example.com/new", label="new", embedding=[1.0, 0.0]
    )
    assert len(search_index([1.0, 0.0], 10, index)) == 3
    assert len(search_index([1.0, 0.0], 10, load_search_index())) == 4


def test_numpy_search_handles_empty_and_dimension_mismatch(search_database):
    assert search_index([1.0, 0.0], 5, load_search_index()) == []
    with pytest.raises(ValueError, match="zero vector"):
        search_index([0.0, 0.0], 5, {})
    with pytest.raises(ValueError, match="k must be at least 1"):
        search_index([1.0, 0.0], 0, {})

    sqlite.insert_embedding(
        url="https://example.com/one", label="one", embedding=[1.0, 0.0]
    )
    sqlite.insert_embedding(
        url="https://example.com/two", label="two", embedding=[1.0, 0.0, 0.0]
    )
    with pytest.raises(ValueError, match="Embedding dimension mismatch"):
        search_index([1.0, 0.0], 5, load_search_index())


def test_numpy_index_filters_models_and_skips_invalid_dimensions(search_database):
    sqlite.insert_embedding(
        url="https://example.com/valid", label="valid", embedding=[1.0, 0.0]
    )
    sqlite.insert_embedding(
        url="https://example.com/other-model",
        label="other-model",
        embedding=[1.0, 0.0],
        model_name="other",
    )
    sqlite.insert_embedding(
        url="https://example.com/invalid", label="invalid", embedding=[1.0, 0.0]
    )
    with sqlite.get_connection() as connection:
        connection.execute(
            "UPDATE embeddings SET dimensions = 3 WHERE image_id = "
            "(SELECT id FROM images WHERE title = 'invalid')"
        )
    results = search_index([1.0, 0.0], 10, load_search_index())
    assert [match.title for match in results] == ["valid"]


def test_snapshot_preserves_search_results_and_contains_only_metadata(
    search_database, tmp_path, monkeypatch
):
    for name, vector in [("first", [1.0, 0.0]), ("second", [0.0, 1.0])]:
        sqlite.insert_embedding(
            url=f"https://example.com/{name}", label=name, embedding=vector
        )
    expected = search_index([1.0, 0.2], 2, load_search_index())
    directory = tmp_path / "snapshot"
    search_snapshot.create_snapshot(sqlite.DB_PATH, directory)
    monkeypatch.setattr(sqlite, "DB_PATH", directory / "metadata.sqlite3")

    actual = search_index([1.0, 0.2], 2, search_snapshot.load_snapshot(directory))
    assert actual == expected
    with sqlite.get_connection() as connection:
        tables = {
            row["name"] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert tables == {"images"}


def test_snapshot_rejects_mismatched_model_and_corrupt_files(
    search_database, tmp_path, monkeypatch
):
    sqlite.insert_embedding(
        url="https://example.com/one", label="one", embedding=[1.0, 0.0]
    )
    directory = tmp_path / "snapshot"
    search_snapshot.create_snapshot(sqlite.DB_PATH, directory)
    with monkeypatch.context() as context:
        context.setattr(search_snapshot, "MODEL_REVISION", "different")
        with pytest.raises(ValueError, match="CLIP model"):
            search_snapshot.load_snapshot(directory)
    with (directory / "metadata.sqlite3").open("ab") as file:
        file.write(b"corruption")
    with pytest.raises(ValueError, match="checksum mismatch"):
        search_snapshot.load_snapshot(directory)


def test_snapshot_missing_file_is_an_error(search_database, tmp_path):
    with pytest.raises(FileNotFoundError):
        search_snapshot.load_snapshot(tmp_path)
