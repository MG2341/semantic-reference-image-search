from __future__ import annotations

import unicodedata


def normalize_filter_value(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value)
    normalized = unicodedata.normalize("NFKC", normalized.casefold())
    normalized = " ".join(normalized.split())
    return normalized or None
