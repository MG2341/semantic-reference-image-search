from contextlib import closing
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web
from backend.bootstrap import Encoder
from backend.domain.medium_categories import MEDIUM_CATEGORIES
from backend.search import search_snapshot
from backend.storage import sqlite
from backend.search.index import load_search_index, search_index


class _SearchEmbedding:
    def __getitem__(self, index):
        assert index == 0
        return self

    def tolist(self):
        return [1.0, 0.0]


@pytest.fixture
def search_database(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite, "DB_PATH", tmp_path / "search.db")
    sqlite.init_db()


@pytest.mark.parametrize("snapshot", [False, True])
def test_search_endpoints_filter_by_multiple_institutions(
    search_database, tmp_path, monkeypatch, snapshot
):
    images = [
        ("met", "The Metropolitan Museum of Art", [0.8, 0.6], "Oil on canvas"),
        ("whitney", "Whitney Museum of American Art", [0.9, 0.1], "Oil on canvas"),
        ("cleveland", "Cleveland Museum of Art", [1.0, 0.0], "Drawing on paper"),
        ("unknown", "Unknown", [0.7, 0.7], "Oil on canvas"),
    ]
    for title, institution, vector, medium in images:
        sqlite.insert_embedding(
            f"https://example.com/{title}",
            title,
            vector,
            source_institution=institution,
            source_category="museum",
            medium=medium,
        )
    with closing(sqlite.get_connection()) as connection:
        connection.execute(
            "UPDATE images SET source_institution = '' WHERE title = 'unknown'"
        )
        connection.commit()

    snapshot_dir = None
    if snapshot:
        snapshot_dir = tmp_path / "snapshot"
        search_snapshot.create_snapshot(sqlite.DB_PATH, snapshot_dir)
        monkeypatch.setattr(sqlite, "DB_PATH", snapshot_dir / "metadata.sqlite3")

    encoder = Encoder(
        "model",
        "processor",
        lambda *args: _SearchEmbedding(),
        lambda *args: _SearchEmbedding(),
    )
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: encoder)
    monkeypatch.setattr(web, "load_search_index", load_search_index)
    monkeypatch.setattr(web, "SEARCH_SNAPSHOT_DIR", snapshot_dir)

    image_bytes = BytesIO()
    Image.new("RGB", (1, 1), color="white").save(image_bytes, format="PNG")
    filters = [
        ("source_institution", "The Metropolitan Museum of Art"),
        ("source_institution", "Whitney Museum of American Art"),
        ("medium", "Oil colors"),
    ]
    with TestClient(web.app) as client:
        options = client.get(
            "/api/filter-options", params={"field": "source_institution"}
        )
        text_response = client.get("/search", params=[("q", "painting"), *filters])
        image_response = client.post(
            "/search/image",
            params=filters,
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )
        unknown = client.get(
            "/search", params={"q": "painting", "source_institution": "Unknown"}
        )
        cleveland = client.get(
            "/search",
            params={"q": "painting", "source_institution": "Cleveland Museum of Art"},
        )
        missing = client.get(
            "/search", params={"q": "painting", "source_institution": "Missing"}
        )
        invalid = client.get(
            "/search", params={"q": "painting", "source_institution": "  "}
        )
        invalid_image = client.post(
            "/search/image",
            params={"source_institution": "  "},
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )

    assert options.status_code == 200
    assert options.json() == [
        "Cleveland Museum of Art",
        "The Metropolitan Museum of Art",
        "Unknown",
        "Whitney Museum of American Art",
    ]
    for response in (text_response, image_response):
        assert response.status_code == 200
        assert [item["title"] for item in response.json()] == ["whitney", "met"]
    assert [item["title"] for item in unknown.json()] == ["unknown"]
    assert [item["title"] for item in cleveland.json()] == ["cleveland"]
    assert missing.status_code == 200
    assert missing.json() == []
    assert invalid.status_code == 422
    assert invalid_image.status_code == 422


@pytest.mark.parametrize("snapshot", [False, True])
def test_search_endpoints_filter_by_source_and_overlapping_dates(
    search_database, tmp_path, monkeypatch, snapshot
):
    images = [
        (
            "museum-range",
            [0.8, 0.6],
            "museum",
            "1920–1930",
            "Painting",
            "Drawing on paper",
        ),
        ("museum-old", [1.0, 0.0], "museum", "1890", "Painting", "Oil on canvas"),
        (
            "reference-range",
            [0.99, 0.01],
            "reference_website",
            "1910",
            "Painting",
            "DRAWING ON PAPER",
        ),
        ("museum-unknown-date", [0.95, 0.05], "museum", "n.d.", "Sculpture", None),
        ("museum-mixed", [0.7, 0.7], "museum", "1910", "Drawing", "Watercolor and gouache"),
        ("museum-unknown", [0.6, 0.8], "museum", "1910", "Painting", None),
        ("museum-other", [0.5, 0.9], "museum", "1910", "Book", "Fiber paper"),
        ("museum-metal", [0.6, 0.8], "museum", "1910", "Medal", "Bronze"),
        ("museum-textile", [0.6, 0.8], "museum", "1910", "Textile", "Silk"),
        ("museum-glass", [0.6, 0.8], "museum", "1910", "Vase", "Glass"),
        ("museum-wood", [0.6, 0.8], "museum", "1910", "Furniture", "Wood"),
        ("museum-stone", [0.6, 0.8], "museum", "1910", "Jade", "Jade"),
    ]
    for title, vector, category, date, object_type, medium in images:
        sqlite.insert_embedding(
            f"https://example.com/{title}",
            title,
            vector,
            date=date,
            source_category=category,
            object_name=object_type,
            medium=medium,
        )

    snapshot_dir = None
    if snapshot:
        snapshot_dir = tmp_path / "snapshot"
        search_snapshot.create_snapshot(sqlite.DB_PATH, snapshot_dir)
        monkeypatch.setattr(sqlite, "DB_PATH", snapshot_dir / "metadata.sqlite3")

    encoder = Encoder(
        "model",
        "processor",
        lambda *args: _SearchEmbedding(),
        lambda *args: _SearchEmbedding(),
    )
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: encoder)
    monkeypatch.setattr(web, "load_search_index", load_search_index)
    monkeypatch.setattr(web, "SEARCH_SNAPSHOT_DIR", snapshot_dir)

    image_bytes = BytesIO()
    Image.new("RGB", (1, 1), color="white").save(image_bytes, format="PNG")
    filters = {
        "source_category": "museum",
        "date_from": 1900,
        "date_to": 1925,
        "medium": "  DRAWING ",
        "object_type": "painting",
    }

    with TestClient(web.app) as client:
        text_response = client.get("/search", params={"q": "painting", **filters})
        image_response = client.post(
            "/search/image",
            params=filters,
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )
        empty_response = client.get(
            "/search",
            params={"q": "painting", "source_category": "movie_screencaps_website"},
        )
        invalid_range_response = client.get(
            "/search",
            params={"q": "painting", "date_from": 1925, "date_to": 1900},
        )
        invalid_medium_response = client.get(
            "/search",
            params={"q": "painting", "medium": "   "},
        )
        unknown_medium_response = client.get(
            "/search",
            params={"q": "painting", "medium": "Unknown"},
        )
        other_medium_response = client.get(
            "/search",
            params={"q": "painting", "medium": "Other"},
        )
        material_responses = {
            category: client.get(
                "/search", params={"q": "painting", "medium": category}
            )
            for category in ("Metal", "Textiles/Fiber", "Glass", "Wood", "Stone")
        }
        unsupported_medium_response = client.get(
            "/search",
            params={"q": "painting", "medium": "oil on canvas"},
        )
        mixed_medium_response = client.get(
            "/search",
            params=[
                ("q", "painting"),
                ("medium", "Gouache"),
                ("medium", "Watercolors"),
            ],
        )
        mixed_medium_image_response = client.post(
            "/search/image",
            params=[("medium", "Gouache"), ("medium", "Watercolors")],
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )
        unsupported_medium_image_response = client.post(
            "/search/image",
            params={"medium": "oil on canvas"},
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )
        multiple_values_response = client.get(
            "/search",
            params=[
                ("q", "painting"),
                ("medium", "drawing"),
                ("medium", "oil colors"),
                ("object_type", "painting"),
            ],
        )
        multiple_values_image_response = client.post(
            "/search/image",
            params=[
                ("medium", "drawing"),
                ("medium", "oil colors"),
                ("object_type", "painting"),
            ],
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )
        medium_options = client.get(
            "/api/filter-options",
            params={"field": "medium"},
        )
        object_type_options = client.get(
            "/api/filter-options",
            params={"field": "object_type"},
        )
        medium_suggestions = client.get(
            "/api/filter-suggestions",
            params={"field": "medium", "prefix": "draw"},
        )
        object_type_suggestions = client.get(
            "/api/filter-suggestions",
            params={"field": "object_type", "prefix": "PAI"},
        )

    assert text_response.status_code == 200
    assert [item["title"] for item in text_response.json()] == ["museum-range"]
    assert image_response.status_code == 200
    assert [item["title"] for item in image_response.json()] == ["museum-range"]
    assert empty_response.status_code == 200
    assert empty_response.json() == []
    assert invalid_range_response.status_code == 422
    assert invalid_medium_response.status_code == 422
    assert unsupported_medium_response.status_code == 422
    assert unsupported_medium_image_response.status_code == 422
    assert [item["title"] for item in unknown_medium_response.json()] == ["museum-unknown"]
    assert [item["title"] for item in other_medium_response.json()] == ["museum-other"]
    assert {
        category: [item["title"] for item in response.json()]
        for category, response in material_responses.items()
    } == {
        "Metal": ["museum-metal"],
        "Textiles/Fiber": ["museum-textile"],
        "Glass": ["museum-glass"],
        "Wood": ["museum-wood"],
        "Stone": ["museum-stone"],
    }
    assert [item["title"] for item in mixed_medium_response.json()] == ["museum-mixed"]
    assert [item["title"] for item in mixed_medium_image_response.json()] == ["museum-mixed"]
    assert mixed_medium_response.json()[0]["medium"] == "Watercolor and gouache"
    assert {
        item["title"] for item in multiple_values_response.json()
    } == {"museum-range", "museum-old", "reference-range"}
    assert {
        item["title"] for item in multiple_values_image_response.json()
    } == {"museum-range", "museum-old", "reference-range"}
    assert medium_options.json() == list(MEDIUM_CATEGORIES)
    assert object_type_options.json() == [
        "Book", "Drawing", "Furniture", "Jade", "Medal",
        "Painting", "Sculpture", "Textile", "Vase",
    ]
    assert medium_suggestions.status_code == 200
    assert medium_suggestions.json() == ["Drawing"]
    assert object_type_suggestions.status_code == 200
    assert object_type_suggestions.json() == ["Painting"]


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
    actual = search_index([1.0, 0.2], 3, index)
    # Hand-computed cosine scores: the query [1, 0.2] has length sqrt(1.04).
    assert [match.title for match in actual] == ["close", "tie", "far"]
    assert [match.score for match in actual] == pytest.approx(
        [1 / 1.04**0.5, 1 / 1.04**0.5, 0.2 / 1.04**0.5], abs=1e-6
    )
    with sqlite.get_connection() as connection:
        far_id = connection.execute(
            "SELECT id FROM images WHERE title = 'far'"
        ).fetchone()["id"]
    assert [
        match.title
        for match in search_index([1.0, 0.0], 3, index, allowed_ids={far_id})
    ] == ["far"]
    assert search_index([1.0, 0.0], 3, index, allowed_ids=set()) == []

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
            url=f"https://example.com/{name}",
            label=name,
            embedding=vector,
            thumbnail_url=f"https://example.com/{name}-thumbnail",
            thumbnail_width=320,
            thumbnail_height=240,
        )
    expected = search_index([1.0, 0.2], 2, load_search_index())
    assert expected[0].image_url == "https://example.com/first"
    assert expected[0].thumbnail_url == "https://example.com/first-thumbnail"
    assert (expected[0].thumbnail_width, expected[0].thumbnail_height) == (320, 240)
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
    assert tables == {"images", "image_medium_categories"}


@pytest.mark.parametrize("snapshot", [False, True])
def test_random_gallery_excludes_seen_images_and_handles_exhaustion(
    search_database, tmp_path, monkeypatch, snapshot
):
    for i in range(1, 7):
        sqlite.insert_embedding(
            url=f"https://example.com/image-{i}",
            label=f"Image {i}",
            embedding=[1.0, 0.0],
            thumbnail_width=320,
            thumbnail_height=240,
        )
    if snapshot:
        directory = tmp_path / "snapshot"
        search_snapshot.create_snapshot(sqlite.DB_PATH, directory)
        monkeypatch.setattr(sqlite, "DB_PATH", directory / "metadata.sqlite3")

    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: object())
    monkeypatch.setattr(web, "load_search_index", lambda: {})
    monkeypatch.setattr(web, "SEARCH_SNAPSHOT_DIR", None)
    seen = set()
    with TestClient(web.app) as client:
        for _ in range(3):
            response = client.post(
                "/gallery/random?k=2",
                json={"exclude_ids": list(seen) + list(range(10000, 11200))},
            )
            assert response.status_code == 200
            items = response.json()
            ids = {item["id"] for item in items}
            assert len(items) == len(ids) == 2
            assert not seen.intersection(ids)
            assert all(item["thumbnail_url"] == item["image_url"] for item in items)
            assert all((item["thumbnail_width"], item["thumbnail_height"]) == (320, 240)
                       for item in items)
            assert all("score" not in item for item in items)
            seen.update(ids)

        assert client.post("/gallery/random?k=2", json={"exclude_ids": list(seen)}).json() == []
        assert client.post("/gallery/random?k=101", json={"exclude_ids": []}).status_code == 422
        assert client.post("/gallery/random", json={"exclude_ids": [0]}).status_code == 422


def test_random_gallery_applies_source_and_year_filters(search_database, monkeypatch):
    for i, (source, year) in enumerate(
        [("Met", "1850"), ("Met", "1950"), ("Louvre", "1850"), ("Louvre", "1950")], 1
    ):
        sqlite.insert_embedding(
            url=f"https://example.com/filtered-{i}",
            label=f"Image {i}",
            embedding=[1.0, 0.0],
            source_institution=source,
            date=year,
        )
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: object())
    monkeypatch.setattr(web, "load_search_index", lambda: {})
    monkeypatch.setattr(web, "SEARCH_SNAPSHOT_DIR", None)
    with TestClient(web.app) as client:
        response = client.post(
            "/gallery/random?k=10&source_institution=Louvre&date_to=1900",
            json={"exclude_ids": []},
        )
        assert response.status_code == 200
        assert [(i["museum"], i["date"]) for i in response.json()] == [("Louvre", "1850")]
        empty = client.post(
            "/gallery/random?source_institution=Nowhere", json={"exclude_ids": []}
        )
        assert empty.json() == []
        invalid = client.post(
            "/gallery/random?date_from=1900&date_to=1800", json={"exclude_ids": []}
        )
        assert invalid.status_code == 422


def test_search_random_gallery_and_new_snapshots_support_old_metadata(
    search_database, tmp_path, monkeypatch
):
    sqlite.insert_embedding("https://example.com/one", "one", [1.0, 0.0])
    index = load_search_index()
    with sqlite.get_connection() as connection:
        connection.execute("ALTER TABLE images DROP COLUMN thumbnail_width")
        connection.execute("ALTER TABLE images DROP COLUMN thumbnail_height")
    match = search_index([1.0, 0.0], 1, index)[0]
    assert (match.thumbnail_width, match.thumbnail_height) == (None, None)
    row = sqlite.random_image_rows(1, set())[0]
    assert (row["thumbnail_width"], row["thumbnail_height"]) == (None, None)

    directory = tmp_path / "legacy-snapshot"
    search_snapshot.create_snapshot(sqlite.DB_PATH, directory)
    monkeypatch.setattr(sqlite, "DB_PATH", directory / "metadata.sqlite3")
    match = search_index([1.0, 0.0], 1, search_snapshot.load_snapshot(directory))[0]
    assert (match.thumbnail_width, match.thumbnail_height) == (None, None)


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
