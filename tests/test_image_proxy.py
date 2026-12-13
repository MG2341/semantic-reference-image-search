import email.message
import urllib.error
import urllib.request

import pytest

from backend.api import image_proxy
from backend.api.image_proxy import (
    FetchedImage,
    ImageNotFoundError,
    ImageTooLargeError,
    InvalidImageUrlError,
    UpstreamImageError,
    fetch_image,
    validate_image_url,
)

ALLOWED_URL = "https://images.metmuseum.org/CRDImages/ep/original/DP-1.jpg"


class _Headers:
    def __init__(self, content_type: str, content_length: str | None = None):
        self.content_type = content_type
        self.content_length = content_length

    def get_content_type(self) -> str:
        return self.content_type

    def get(self, name: str, default=None):
        return self.content_length if name.lower() == "content-length" else default


class _Response:
    def __init__(
        self,
        chunks: list[bytes],
        content_type: str = "image/jpeg",
        content_length: str | None = None,
    ):
        self.headers = _Headers(content_type, content_length)
        self._chunks = list(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def read(self, size: int) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""


def _open_returning(response):
    def _open(url: str):
        assert url == ALLOWED_URL
        return response

    return _open


def test_fetch_image_returns_content_and_media_type(monkeypatch):
    monkeypatch.setattr(
        image_proxy, "_open", _open_returning(_Response([b"first", b"second"]))
    )
    assert fetch_image(ALLOWED_URL) == FetchedImage(
        content=b"firstsecond", media_type="image/jpeg"
    )


@pytest.mark.parametrize(
    "url",
    [
        "ftp://images.metmuseum.org/a.jpg",
        "https://user:password@images.metmuseum.org/a.jpg",
        "https://images.metmuseum.org:8080/a.jpg",
        "https://evil.example.com/a.jpg",
        "https://images.metmuseum.org.evil.example/a.jpg",
        "javascript:alert(1)",
        "not a url",
    ],
)
def test_validate_image_url_rejects_other_urls(url):
    with pytest.raises(InvalidImageUrlError):
        validate_image_url(url)


@pytest.mark.parametrize(
    "url",
    [
        ALLOWED_URL,
        "https://openaccess-cdn.clevelandart.org/1915.534/1915.534_web.jpg",
        "https://whitneymedia.org/assets/artwork/2716/74_72a-c_cropped.jpg",
        "http://images.metmuseum.org/legacy.jpg",
    ],
)
def test_validate_image_url_accepts_museum_image_hosts(url):
    assert validate_image_url(url) == url


def test_validate_image_url_accepts_redirects_to_allowed_hosts():
    handler = image_proxy._AllowedHostRedirectHandler()
    request = urllib.request.Request(ALLOWED_URL)
    redirected = handler.redirect_request(
        request,
        None,
        302,
        "Found",
        email.message.Message(),
        "https://openaccess-cdn.clevelandart.org/another.jpg",
    )
    assert redirected.full_url == "https://openaccess-cdn.clevelandart.org/another.jpg"


def test_validate_image_url_rejects_redirects_to_other_hosts():
    handler = image_proxy._AllowedHostRedirectHandler()
    request = urllib.request.Request(ALLOWED_URL)
    with pytest.raises(InvalidImageUrlError):
        handler.redirect_request(
            request, None, 302, "Found", email.message.Message(), "https://evil.example.com/x.jpg"
        )


def test_fetch_image_rejects_non_image_responses(monkeypatch):
    monkeypatch.setattr(
        image_proxy,
        "_open",
        _open_returning(_Response([b"<html></html>"], content_type="text/html")),
    )
    with pytest.raises(UpstreamImageError):
        fetch_image(ALLOWED_URL)


def test_fetch_image_rejects_declared_oversized_images(monkeypatch):
    monkeypatch.setattr(
        image_proxy,
        "_open",
        _open_returning(
            _Response([b"tiny"], content_length=str(image_proxy.MAX_IMAGE_BYTES + 1))
        ),
    )
    with pytest.raises(ImageTooLargeError):
        fetch_image(ALLOWED_URL)


def test_fetch_image_rejects_oversized_downloads(monkeypatch):
    monkeypatch.setattr(image_proxy, "MAX_IMAGE_BYTES", 5)
    monkeypatch.setattr(image_proxy, "_open", _open_returning(_Response([b"1234", b"5678"])))
    with pytest.raises(ImageTooLargeError):
        fetch_image(ALLOWED_URL)


def test_fetch_image_rejects_empty_downloads(monkeypatch):
    monkeypatch.setattr(image_proxy, "_open", _open_returning(_Response([])))
    with pytest.raises(UpstreamImageError):
        fetch_image(ALLOWED_URL)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (urllib.error.HTTPError(ALLOWED_URL, 404, "Not Found", {}, None), ImageNotFoundError),
        (urllib.error.HTTPError(ALLOWED_URL, 410, "Gone", {}, None), ImageNotFoundError),
        (urllib.error.HTTPError(ALLOWED_URL, 500, "Error", {}, None), UpstreamImageError),
        (urllib.error.URLError("unreachable"), UpstreamImageError),
        (TimeoutError(), UpstreamImageError),
        (ConnectionResetError(), UpstreamImageError),
    ],
)
def test_fetch_image_maps_transport_failures(monkeypatch, error, expected):
    def _open(url: str):
        raise error

    monkeypatch.setattr(image_proxy, "_open", _open)
    with pytest.raises(expected):
        fetch_image(ALLOWED_URL)
