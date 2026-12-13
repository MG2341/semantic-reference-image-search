"""Image hosts whose artwork images may be fetched through the image proxy.

The proxy only reads pixels from hosts listed here. Browsers cannot read the
pixels of an image from another website unless that website sends CORS headers,
and the Met and Cleveland image servers do not, so the proxy re-serves those
images from our own domain.

Add a host here when adding a museum scraper. The hosts are kept in this
module rather than in the scraper modules because the scrapers import
``requests``, which the web server does not install.
"""

from __future__ import annotations

# Met Museum images (backend/ingestion/met.py)
# Cleveland Museum images (backend/ingestion/cleveland.py)
# Whitney Museum images (backend/ingestion/whitney.py)
ALLOWED_IMAGE_HOSTS: frozenset[str] = frozenset(
    {
        "images.metmuseum.org",
        "openaccess-cdn.clevelandart.org",
        "whitneymedia.org",
    }
)


def is_allowed_image_host(host: str) -> bool:
    return host.lower() in ALLOWED_IMAGE_HOSTS
