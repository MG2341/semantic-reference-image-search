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
    "Metal",
    "Textiles/Fiber",
    "Glass",
    "Wood",
    "Stone",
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
    "Metal",
    "Textiles/Fiber",
    "Glass",
    "Wood",
    "Stone",
    "Other",
    "Unknown",
)

_CATEGORIES_BY_NORMALIZED_NAME = {
    normalize_filter_value(category): category for category in MEDIUM_CATEGORIES
}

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
    "Metal": re.compile(r"\b(?:bronze|silver|gold|copper|iron|brass|steel|pewter|metal|alloy)\b"),
    "Textiles/Fiber": re.compile(
        r"\b(?:silk(?![ -]?screen)|wool|cotton|linen|lace(?![ -]+agate)|"
        r"textiles?|embroidery|threads?|velvet|tapestr(?:y|ies)|fabric|"
        r"woven fib(?:er|re)s?)\b"
    ),
    "Glass": re.compile(r"\bglass\b"),
    "Wood": re.compile(
        r"\b(?:wood(?![ -]+(?:engravings?|blocks?|cuts?))|wooden|"
        r"mahogany|walnut|oak|pine)\b"
    ),
    "Stone": re.compile(r"\b(?:stone|marble|limestone|granite|jade|alabaster|quartz)\b"),
}

_OBJECT_PATTERNS: dict[MediumCategory, re.Pattern[str]] = {
    "Drawing": re.compile(r"\bdrawings?\b"),
    "Sculpture": re.compile(r"\bsculptures?\b"),
    "Photography": re.compile(r"\b(?:photographs?|photography)\b"),
    "Ceramics": re.compile(r"\bceramics?\b"),
    "Metal": re.compile(r"\bmetalwork\b"),
    "Textiles/Fiber": re.compile(r"\b(?:textiles?|lace|embroidery|garments?|velvet)\b"),
    "Glass": re.compile(r"\bglass\b"),
    "Wood": re.compile(r"\b(?:wood|woodwork)\b"),
    "Stone": re.compile(r"\b(?:stone|jade|marble)\b"),
}
_PRINT_OBJECT_PATTERN = re.compile(r"\bprints?\b")


def normalize_medium_categories(
    values: list[str] | None,
) -> list[str] | None:
    if values is None:
        return None
    categories: list[str] = []
    for value in values:
        normalized = normalize_filter_value(value)
        if normalized is None:
            raise ValueError("medium must not be empty")
        category = _CATEGORIES_BY_NORMALIZED_NAME.get(normalized)
        if category is None:
            raise ValueError(f"Unknown medium category: {value!r}")
        if category not in categories:
            categories.append(category)
    return categories or None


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
        if category != "Metal" and pattern.search(medium_text)
    }
    categories.update(
        category
        for category, pattern in _OBJECT_PATTERNS.items()
        if pattern.search(object_text)
    )
    metal_text = (
        re.sub(r"\bsilver\b", "", medium_text)
        if "Photography" in categories
        else medium_text
    )
    if _MEDIUM_PATTERNS["Metal"].search(metal_text):
        categories.add("Metal")
    if "Photography" not in categories and _PRINT_OBJECT_PATTERN.search(object_text):
        categories.add("Printmaking")
    if not categories:
        categories.add("Other" if medium_text else "Unknown")
    return frozenset(categories)
