from __future__ import annotations

import re
from typing import Literal

from backend.domain.metadata_normalization import normalize_filter_value

MediumCategory = Literal[
    "Drawing",
    "Oil colors",
    "Gouache",
    "Watercolors",
    "Sculpture",
    "Printmaking",
    "Photography",
    "Acrylic",
    "Pastel",
    "Tempera",
    "Ink",
    "Pencil/Graphite",
    "Charcoal",
    "Ceramics",
    "Mixed Media",
    "Other",
    "Unknown",
]

MEDIUM_CATEGORIES: tuple[MediumCategory, ...] = (
    "Drawing",
    "Oil colors",
    "Gouache",
    "Watercolors",
    "Sculpture",
    "Printmaking",
    "Photography",
    "Acrylic",
    "Pastel",
    "Tempera",
    "Ink",
    "Pencil/Graphite",
    "Charcoal",
    "Ceramics",
    "Mixed Media",
    "Other",
    "Unknown",
)

_MEDIUM_PATTERNS: dict[MediumCategory, re.Pattern[str]] = {
    "Drawing": re.compile(r"\bdrawings?\b"),
    "Oil colors": re.compile(r"\boil\b"),
    "Gouache": re.compile(r"\bgouache\b"),
    "Watercolors": re.compile(r"\bwatercolou?rs?\b"),
    "Printmaking": re.compile(
        r"\b(?:lithograph(?:y|s)?|etching(?:s)?|engravings?|woodcuts?|"
        r"woodblocks?|wood engravings?|screen[ -]?prints?|linocuts?|"
        r"intaglio|drypoints?|monotypes?|photogravures?)\b"
    ),
    "Photography": re.compile(
        r"\b(?:photographs?|photography|chromogenic|polaroid|cyanotypes?|"
        r"gelatin silver prints?|albumen prints?|platinum prints?)\b"
    ),
    "Acrylic": re.compile(r"\bacrylics?\b"),
    "Pastel": re.compile(r"\bpastels?\b"),
    "Tempera": re.compile(r"\btempera\b"),
    "Ink": re.compile(r"\binks?\b"),
    "Pencil/Graphite": re.compile(r"\b(?:pencils?|graphite)\b"),
    "Charcoal": re.compile(r"\bcharcoal\b"),
    "Ceramics": re.compile(
        r"\b(?:ceramics?|porcelain|stoneware|earthenware|terracotta|pottery)\b"
    ),
    "Mixed Media": re.compile(r"\bmixed[ -]+media\b"),
}

_OBJECT_PATTERNS: dict[MediumCategory, re.Pattern[str]] = {
    "Drawing": re.compile(r"\bdrawings?\b"),
    "Sculpture": re.compile(r"\bsculptures?\b"),
    "Photography": re.compile(r"\b(?:photographs?|photography)\b"),
    "Ceramics": re.compile(r"\bceramics?\b"),
}
_PRINT_OBJECT_PATTERN = re.compile(r"\bprints?\b")


def classify_medium(
    medium: str | None,
    object_name: str | None,
    classification: str | None,
) -> frozenset[MediumCategory]:
    medium_text = normalize_filter_value(medium) or ""
    if medium_text in {"unknown", "not known", "not specified", "unspecified", "n/a"}:
        medium_text = ""
    object_text = " ".join(
        normalized
        for value in (object_name, classification)
        if (normalized := normalize_filter_value(value)) is not None
    )
    categories = {
        category
        for category, pattern in _MEDIUM_PATTERNS.items()
        if pattern.search(medium_text)
    }
    categories.update(
        category
        for category, pattern in _OBJECT_PATTERNS.items()
        if pattern.search(object_text)
    )
    if "Photography" not in categories and _PRINT_OBJECT_PATTERN.search(object_text):
        categories.add("Printmaking")
    if not categories:
        categories.add("Other" if medium_text else "Unknown")
    return frozenset(categories)
