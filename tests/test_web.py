from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web
from backend.bootstrap import Encoder
from backend.api import routes
from backend.api.image_proxy import FetchedImage
from backend.search.index import SearchMatch


class _Embedding:
    def __getitem__(self, index):
        assert index == 0
        return self

    def tolist(self):
        return [1.0, 0.0]


def _fake_encoder():
    return Encoder("model", "processor", lambda *args: _Embedding(), lambda *args: _Embedding())


def test_search_endpoint_loads_resources_at_startup(monkeypatch):
    calls = {"model": 0, "index": 0, "search": 0}
    match = SearchMatch(
        id=7,
        title="A painting",
        artist="An artist",
        date="1900",
        image_url="https://example.com/full.jpg",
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
        return _fake_encoder()

    def load_index():
        calls["index"] += 1
        return "index"

    def search_index(embedding, k, index):
        assert embedding == [1.0, 0.0]
        assert k == 1
        assert index == "index"
        calls["search"] += 1
        return [match]

    monkeypatch.setattr(web, "load_encoder", load_encoder)
    monkeypatch.setattr(web, "load_search_index", load_index)
    monkeypatch.setattr(routes, "search_index", search_index)

    image_bytes = BytesIO()
    Image.new("RGB", (1, 1), color="white").save(image_bytes, format="PNG")

    with TestClient(web.app) as client:
        page_response = client.get("/")
        css_response = client.get("/static/styles.css")
        js_response = client.get("/static/app.js")
        gallery_response = client.get("/static/gallery.js")
        filters_response = client.get("/static/filters.js")
        choice_filter_response = client.get("/static/choice-filter-ui.js")
        artwork_viewer_response = client.get("/static/artwork-viewer.js")
        response = client.get("/search?q=painting&k=1")
        second_response = client.get("/search?q=painting&k=1")
        image_response = client.post(
            "/search/image?k=1",
            files={"file": ("reference.png", image_bytes.getvalue(), "image/png")},
        )

    assert page_response.status_code == 200
    assert 'href="/static/styles.css"' in page_response.text
    assert 'type="module" src="/static/app.js"' in page_response.text
    assert 'id="medium-filter"' in page_response.text
    assert 'id="year-filter"' in page_response.text
    assert "selected-file" in page_response.text
    assert css_response.status_code == 200
    assert css_response.headers["content-type"].startswith("text/css")
    assert ".selected-file" in css_response.text
    assert js_response.status_code == 200
    assert "javascript" in js_response.headers["content-type"]
    assert "Semantic Reference Image Search" in js_response.text
    assert "Choose image" in js_response.text
    assert "createObjectURL" in js_response.text
    assert gallery_response.status_code == 200
    assert "javascript" in gallery_response.headers["content-type"]
    assert filters_response.status_code == 200
    assert "javascript" in filters_response.headers["content-type"]
    assert choice_filter_response.status_code == 200
    assert "javascript" in choice_filter_response.headers["content-type"]
    assert artwork_viewer_response.status_code == 200
    assert "javascript" in artwork_viewer_response.headers["content-type"]
    assert response.status_code == 200
    assert response.json()[0] == {
        "id": 7,
        "title": "A painting",
        "artist": "An artist",
        "date": "1900",
        "image_url": "https://example.com/full.jpg",
        "thumbnail_url": "https://example.com/thumb.jpg",
        "thumbnail_width": None,
        "thumbnail_height": None,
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
    assert image_response.json() == response.json()
    assert calls == {"model": 1, "index": 1, "search": 3}


def test_image_proxy_serves_allowed_museum_image(monkeypatch):
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", _fake_encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})
    requested = []

    def fetch_image(url):
        requested.append(url)
        return FetchedImage(content=b"image-bytes", media_type="image/jpeg")

    monkeypatch.setattr(routes, "fetch_image", fetch_image)
    url = "https://images.metmuseum.org/CRDImages/ep/original/DP-1.jpg"

    with TestClient(web.app) as client:
        response = client.get("/api/image-proxy", params={"url": url})

    assert requested == [url]
    assert response.status_code == 200
    assert response.content == b"image-bytes"
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "max-age=86400" in response.headers["cache-control"]


def test_image_proxy_rejects_urls_outside_allowed_hosts(monkeypatch):
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", _fake_encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})

    with TestClient(web.app) as client:
        response = client.get("/api/image-proxy", params={"url": "https://evil.example/x.jpg"})
        missing = client.get("/api/image-proxy")

    assert response.status_code == 400
    assert response.json() == {"detail": "url is not on an allowed artwork image host"}
    assert missing.status_code == 422


def test_image_search_rejects_non_image_upload(monkeypatch):
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", _fake_encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})

    with TestClient(web.app) as client:
        response = client.post(
            "/search/image",
            files={"file": ("reference.txt", b"not an image", "text/plain")},
        )

    assert response.status_code == 415


@pytest.mark.parametrize("kind", ["text", "image"])
def test_warmup_waits_until_ready(monkeypatch, kind):
    entered = Event()
    release = Event()
    encoder = _fake_encoder()._replace(
        **{f"warmup_{kind}": lambda: (entered.set(), release.wait(timeout=5))}
    )
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})

    with TestClient(web.app) as client, ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, f"/api/warmup-{kind}")
        try:
            assert entered.wait(timeout=5)
            assert not future.done()
        finally:
            release.set()
        assert future.result(timeout=5).status_code == 204


@pytest.mark.parametrize("kind", ["text", "image"])
def test_warmup_rate_limit_expires(monkeypatch, kind):
    calls = []
    encoder = _fake_encoder()._replace(**{f"warmup_{kind}": lambda: calls.append(1)})
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})
    monkeypatch.setattr(routes, "WARMUP_LIMIT", 2)

    with TestClient(web.app) as client:
        assert client.post(f"/api/warmup-{kind}").status_code == 204
        assert client.post(f"/api/warmup-{kind}").status_code == 204
        limited = client.post(f"/api/warmup-{kind}")
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert len(calls) == 2
        other_kind = "image" if kind == "text" else "text"
        assert client.post(f"/api/warmup-{other_kind}").status_code == 204
        monkeypatch.setattr(routes, "WARMUP_WINDOW_SECONDS", 0)
        assert client.post(f"/api/warmup-{kind}").status_code == 204
        assert len(calls) == 4


@pytest.mark.parametrize("kind", ["text", "image"])
def test_warmup_surfaces_load_failure(monkeypatch, kind):
    def fail():
        raise RuntimeError("model load failed")

    encoder = _fake_encoder()._replace(**{f"warmup_{kind}": fail})
    monkeypatch.setattr(web, "initialize_database", lambda: None)
    monkeypatch.setattr(web, "load_encoder", lambda: encoder)
    monkeypatch.setattr(web, "load_search_index", lambda: {})

    with TestClient(web.app, raise_server_exceptions=False) as client:
        assert client.post(f"/api/warmup-{kind}").status_code == 500
