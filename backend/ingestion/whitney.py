from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

from backend.ingestion.models import ScrapedImage

WHITNEY_API_URL = "https://whitney.org/api/artworks"
WHITNEY_SOURCE_INSTITUTION = "Whitney Museum of American Art"
USER_AGENT = "reference-image-searcher/0.1"


@dataclass(frozen=True)
class WhitneyDiscoveryResult:
    images: list[ScrapedImage]
    pages_fetched: int
    next_page_url: str | None


def extract_whitney_metadata(record: Mapping[str, Any]) -> dict[str, Any]:
    attributes = record.get("attributes")
    if not isinstance(attributes, Mapping):
        raise ValueError("Whitney artwork has no attributes object")

    image_url = _first_image_url(attributes.get("images"))
    if image_url is None:
        raise ValueError("Whitney artwork has no valid image URL")

    artwork_id = _artwork_id(attributes)
    classification = _string_value(attributes, "classification")
    return {
        "image_url": image_url,
        "source_page_url": f"https://whitney.org/collection/works/{artwork_id}",
        "title": _string_value(attributes, "title"),
        "artist": _string_value(attributes, "display_artist_text"),
        "date": _string_value(attributes, "display_date"),
        "thumbnail_url": image_url,
        "credit_line": _string_value(attributes, "credit_line"),
        "object_name": classification,
        "medium": _string_value(attributes, "medium"),
        "dimensions": _string_value(attributes, "dimensions"),
        "department": _string_value(attributes, "department"),
        "classification": classification,
        "accession_number": _string_value(attributes, "accession_number"),
        "source_institution": WHITNEY_SOURCE_INSTITUTION,
        "source_category": "museum",
    }


def discover_whitney_images(
    max_images: int | None = 20,
    *,
    all_records: bool = False,
    start_page: int = 1,
    max_pages: int | None = None,
    retries: int = 3,
) -> WhitneyDiscoveryResult:
    if max_images is not None and max_images < 1:
        raise ValueError("max_images must be at least 1")
    if not all_records and max_images is None:
        raise ValueError("max_images is required unless all_records is true")
    if start_page < 1:
        raise ValueError("start_page must be at least 1")
    if max_pages is not None and max_pages < 1:
        raise ValueError("max_pages must be at least 1")
    if retries < 0:
        raise ValueError("retries cannot be negative")

    images: list[ScrapedImage] = []
    seen_urls: set[str] = set()
    next_page_url: str | None = f"{WHITNEY_API_URL}?page={start_page}"
    pages_fetched = 0

    while next_page_url is not None:
        if max_pages is not None and pages_fetched >= max_pages:
            break
        payload = _get_json(next_page_url, retries)
        records = payload.get("data")
        if not isinstance(records, list):
            raise ValueError("Whitney API response has invalid data")

        for record in records:
            if not isinstance(record, Mapping):
                continue
            try:
                metadata = extract_whitney_metadata(record)
            except ValueError:
                continue
            image_url = metadata["image_url"]
            if image_url in seen_urls:
                continue
            seen_urls.add(image_url)
            images.append(ScrapedImage(source_type="master_artwork", **metadata))
            if len(images) % 1000 == 0:
                print(
                    f"Discovered {len(images)} Whitney image records so far...",
                    flush=True,
                )
            if max_images is not None and len(images) >= max_images:
                return WhitneyDiscoveryResult(
                    images=images,
                    pages_fetched=pages_fetched + 1,
                    next_page_url=_next_page_url(payload),
                )

        pages_fetched += 1
        next_page_url = _next_page_url(payload)

    return WhitneyDiscoveryResult(
        images=images,
        pages_fetched=pages_fetched,
        next_page_url=next_page_url,
    )


def _get_json(url: str, retries: int) -> dict[str, Any]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Whitney API response must be an object")
            return payload
        except requests.RequestException:
            if attempt == retries:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")


def _next_page_url(payload: Mapping[str, Any]) -> str | None:
    links = payload.get("links")
    if not isinstance(links, Mapping):
        return None
    next_url = links.get("next")
    return next_url if isinstance(next_url, str) and next_url.strip() else None


def _first_image_url(images: Any) -> str | None:
    if not isinstance(images, list):
        return None
    for image in images:
        if not isinstance(image, Mapping):
            continue
        url = image.get("url")
        if (
            isinstance(url, str)
            and url.strip()
            and urlparse(url).scheme in {"http", "https"}
        ):
            return url
    return None


def _artwork_id(attributes: Mapping[str, Any]) -> int:
    value = attributes.get("id")
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise ValueError("Whitney artwork has no valid id")


def _string_value(record: Mapping[str, Any], field: str) -> str | None:
    value = record.get(field)
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_whitney_page(url: str | None) -> int | None:
    if not url:
        return None
    query = parse_qs(urlparse(url).query)
    page_values = query.get("page")
    if not page_values:
        return None
    page = page_values[0]
    return int(page) if page.isdigit() else None
