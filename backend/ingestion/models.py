from __future__ import annotations

from backend.domain.models import (
    ImageRecord,
    SOURCE_CATEGORIES,
    SourceCategory,
    SourceType,
)

ScrapedImage = ImageRecord

__all__ = ["ScrapedImage", "SOURCE_CATEGORIES", "SourceCategory", "SourceType"]
