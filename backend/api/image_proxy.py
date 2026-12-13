"""Fetch museum artwork images so the browser can read their pixels.

Artwork images are hosted by museums, and most museum image servers do not
send CORS headers. The browser can display such images but cannot read their
pixels, which an image analysis panel needs. This module fetches the image on
the server, where CORS does not apply, so the API can re-serve it from our own
domain.

Only hosts in :mod:`backend.domain.image_hosts` are fetched, and redirects are
checked again, so the endpoint cannot be used to reach arbitrary URLs.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from backend.domain.image_hosts import is_allowed_image_host

USER_AGENT = "reference-image-searcher/0.1"
TIMEOUT_SECONDS = 30
MAX_IMAGE_BYTES = 60 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({None, 80, 443})


class ImageProxyError(Exception):
    """An artwork image could not be fetched for the proxy."""

    status_code = 502


class InvalidImageUrlError(ImageProxyError):
    """The URL is not an http(s) URL on an allowed museum image host."""

    status_code = 400


class ImageNotFoundError(ImageProxyError):
    """The museum image host reported that the image does not exist."""

    status_code = 404


class ImageTooLargeError(ImageProxyError):
    """The image exceeds the proxy's size limit."""

    status_code = 413


class UpstreamImageError(ImageProxyError):
    """The museum image host failed or returned something that is not an image."""

    status_code = 502


@dataclass(frozen=True)
class FetchedImage:
    content: bytes
    media_type: str


def validate_image_url(url: str) -> str:
    """Return the URL unchanged, or raise :class:`InvalidImageUrlError`."""
    try:
        parsed = urlparse(url)
    except ValueError as error:
        raise InvalidImageUrlError("url is not a valid URL") from error
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise InvalidImageUrlError("url must use http or https")
    if parsed.username or parsed.password:
        raise InvalidImageUrlError("url must not contain credentials")
    try:
        port = parsed.port
    except ValueError as error:
        raise InvalidImageUrlError("url has an invalid port") from error
    if port not in ALLOWED_PORTS:
        raise InvalidImageUrlError("url must use the standard http or https port")
    host = parsed.hostname or ""
    if not is_allowed_image_host(host):
        raise InvalidImageUrlError("url is not on an allowed artwork image host")
    return url


class _AllowedHostRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_image_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str):
    opener = urllib.request.build_opener(_AllowedHostRedirectHandler)
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "image/*"}
    )
    return opener.open(request, timeout=TIMEOUT_SECONDS)


def fetch_image(url: str) -> FetchedImage:
    """Download an artwork image from an allowed host."""
    validate_image_url(url)
    try:
        with _open(url) as response:
            media_type = response.headers.get_content_type()
            if not media_type.startswith("image/"):
                raise UpstreamImageError("the artwork image host did not return an image")
            declared_length = response.headers.get("Content-Length")
            if declared_length and declared_length.isdigit():
                if int(declared_length) > MAX_IMAGE_BYTES:
                    raise ImageTooLargeError("the artwork image is too large")
            chunks: list[bytes] = []
            total = 0
            while chunk := response.read(CHUNK_SIZE):
                total += len(chunk)
                if total > MAX_IMAGE_BYTES:
                    raise ImageTooLargeError("the artwork image is too large")
                chunks.append(chunk)
    except urllib.error.HTTPError as error:
        if error.code in {404, 410}:
            raise ImageNotFoundError("the artwork image does not exist") from error
        raise UpstreamImageError("the artwork image host failed") from error
    except urllib.error.URLError as error:
        raise UpstreamImageError("the artwork image host is unavailable") from error
    except TimeoutError as error:
        raise UpstreamImageError("the artwork image host timed out") from error
    except OSError as error:
        raise UpstreamImageError("the artwork image host failed") from error
    content = b"".join(chunks)
    if not content:
        raise UpstreamImageError("the artwork image host returned an empty image")
    return FetchedImage(content=content, media_type=media_type)
