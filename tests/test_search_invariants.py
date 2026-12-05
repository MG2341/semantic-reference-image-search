import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from backend.search import search_snapshot
from backend.storage import sqlite
from backend.search.index import load_search_index, search_index

ROOT = Path(__file__).resolve().parents[1]
VECTOR_COUNT = 6
DIMENSIONS = 3


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "invariants.db")
    sqlite.init_db()
    rng = np.random.default_rng(1)
    for number in range(VECTOR_COUNT):
        vector = rng.normal(size=DIMENSIONS) * (number + 1)
        sqlite.insert_embedding(
            f"https://example.com/{number}.jpg", f"image {number}", vector.tolist()
        )
    return sqlite.DB_PATH


def test_loaded_index_has_expected_shape_types_and_unit_length(database):
    (index,) = load_search_index().values()

    assert index.vectors.shape == (VECTOR_COUNT, DIMENSIONS)
    assert index.vectors.dtype == np.float32
    assert index.ids.dtype == np.int64
    assert len(index.ids) == len(set(index.ids.tolist())) == VECTOR_COUNT
    # The search ranks with a plain dot product, which is only a cosine score
    # when every stored vector has length 1.
    np.testing.assert_allclose(np.linalg.norm(index.vectors, axis=1), 1.0, rtol=1e-5)


@pytest.mark.parametrize("k", [1, 3, VECTOR_COUNT, VECTOR_COUNT + 5])
def test_search_returns_k_results_best_first(database, k):
    matches = search_index([1.0, 0.5, -0.2], k, load_search_index())

    assert len(matches) == min(k, VECTOR_COUNT)
    scores = [match.score for match in matches]
    assert scores == sorted(scores, reverse=True)
    assert all(-1.0001 <= score <= 1.0001 for score in scores)


def test_query_length_does_not_change_the_ranking(database):
    index = load_search_index()

    short = search_index([1.0, 2.0, 3.0], 4, index)
    long = search_index([10.0, 20.0, 30.0], 4, index)

    assert [match.id for match in short] == [match.id for match in long]
    assert [match.score for match in short] == pytest.approx(
        [match.score for match in long], abs=1e-6
    )


def test_snapshot_ids_match_metadata_rows(database, tmp_path):
    directory = tmp_path / "snapshot"
    search_snapshot.create_snapshot(database, directory)

    (index,) = search_snapshot.load_snapshot(directory).values()
    with closing(sqlite3.connect(directory / "metadata.sqlite3")) as metadata:
        metadata_ids = [row[0] for row in metadata.execute("SELECT id FROM images")]

    assert len(index.ids) == len(index.vectors) == len(metadata_ids) == VECTOR_COUNT
    assert sorted(index.ids.tolist()) == sorted(metadata_ids)


@pytest.mark.skipif(
    not (ROOT / "search_snapshot" / "index.npz").exists(),
    reason="needs the local search_snapshot/ folder",
)
def test_real_deployed_snapshot_is_consistent():
    directory = ROOT / "search_snapshot"
    (index,) = search_snapshot.load_snapshot(directory).values()
    metadata_uri = (directory / "metadata.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(metadata_uri, uri=True)) as metadata:
        metadata_ids = {row[0] for row in metadata.execute("SELECT id FROM images")}

    ids = index.ids.tolist()
    assert len(ids) == len(set(ids)) == len(index.vectors) == len(metadata_ids)
    assert set(ids) == metadata_ids
    np.testing.assert_allclose(np.linalg.norm(index.vectors, axis=1), 1.0, atol=1e-5)
