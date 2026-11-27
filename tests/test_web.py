from io import BytesIO

from PIL import Image
from fastapi.testclient import TestClient

import web
from app.web_search import SearchMatch


class _Embedding:
    def tolist(self):
        return [1.0, 0.0]


class _Encoder:
    def encode_text(self, text):
        return _Embedding()

    def encode_image(self, image):
        return _Embedding()


def test_search_endpoint_loads_resources_at_startup(monkeypatch):
    calls = {"model": 0, "index": 0, "search": 0}
    match = SearchMatch(
        id=7,
        title="A painting",
        artist="An artist",
        date="1900",
        thumbnail_url="https://example.com/thumb.jpg",
        met_page_url="https://example.com/met/7",
        credit_line="Gift",
        museum=None,
        object_name=None,
        medium=None,
        dimensions=None,
        height=None,
        width=None,
        department=None,
        classification=None,
        culture=None,
        period=None,
        dynasty=None,
        reign=None,
        country=None,
        accession_number=None,
        is_public_domain=None,
        score=1.0,
    )

    monkeypatch.setattr(web, "initialize_database", lambda: None)

    def load_encoder():
        calls["model"] += 1
        return _Encoder()

    def load_index():
        calls["index"] += 1
        return "index"

    def search_index(embedding, k, index):
        assert embedding == [1.0, 0.0]
        assert k == 1
        assert index == "index"
        calls["search"] += 1
        return [match]

    monkeypatch.setattr(web, "load_onnx_encoder", load_encoder)
    monkeypatch.setattr(web, "load_search_index", load_index)
    monkeypatch.setattr(web, "search_index", search_index)

    image_bytes = BytesIO()
    Image.new("RGB", (1, 1), color="white").save(image_bytes, format="PNG")

    with TestClient(web.app) as client:
        page_response = client.get("/")
        response = client.get("/search?q=painting&k=1")
        second_response = client.get("/search?q=painting&k=1")
        image_response = client.post(
            "/search/image?k=1",
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )

    assert page_response.status_code == 200
    assert "Semantic Reference Image Search" in page_response.text
    assert "Choose image" in page_response.text
    assert "selected-file" in page_response.text
    assert "createObjectURL" in page_response.text
    assert response.status_code == 200
    assert response.json()[0] == {
        "id": 7,
        "title": "A painting",
        "artist": "An artist",
        "date": "1900",
        "thumbnail_url": "https://example.com/thumb.jpg",
        "met_page_url": "https://example.com/met/7",
        "credit_line": "Gift",
        "museum": None,
        "object_name": None,
        "medium": None,
        "dimensions": None,
        "height": None,
        "width": None,
        "department": None,
        "classification": None,
        "culture": None,
        "period": None,
        "dynasty": None,
        "reign": None,
        "country": None,
        "accession_number": None,
        "is_public_domain": None,
        "score": 1.0,
    }
    assert second_response.status_code == 200
    assert image_response.status_code == 200
    assert image_response.json()[0]["id"] == 7
    assert calls == {"model": 1, "index": 1, "search": 3}


def test_image_search_rejects_non_image_upload(monkeypatch):
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_onnx_encoder", lambda: _Encoder())
    monkeypatch.setattr(web, "load_search_index", lambda: {})

    with TestClient(web.app) as client:
        response = client.post(
            "/search/image",
            files={"file": ("reference.txt", b"not an image", "text/plain")},
        )

    assert response.status_code == 415
