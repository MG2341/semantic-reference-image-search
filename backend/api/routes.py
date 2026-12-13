from __future__ import annotations

import math
import time
from collections import deque
from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from PIL import Image

from backend.api.image_proxy import ImageProxyError, fetch_image
from backend.api.schemas import ArtworkResponse, RandomGalleryRequest, SearchResponse
from backend.domain.medium_categories import normalize_medium_categories
from backend.domain.metadata_normalization import normalize_filter_value
from backend.domain.models import SourceCategory
from backend.search.image_service import prepare_image_for_search
from backend.search.index import SearchIndex, SearchMatch, search_index
from backend.storage.sqlite import (
    filter_values,
    filter_value_suggestions,
    random_image_rows,
    search_candidate_ids,
)

router = APIRouter()

WARMUP_LIMIT = 30
WARMUP_WINDOW_SECONDS = 60


IMAGE_PROXY_CACHE_SECONDS = 24 * 60 * 60


@router.get("/api/image-proxy")
def proxy_image(url: Annotated[str, Query(min_length=1)]) -> Response:
    try:
        image = fetch_image(url)
    except ImageProxyError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return Response(
        content=image.content,
        media_type=image.media_type,
        headers={
            "Cache-Control": f"public, max-age={IMAGE_PROXY_CACHE_SECONDS}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/filter-suggestions", response_model=list[str])
def get_filter_suggestions(
    field: Literal["medium", "object_type"],
    prefix: Annotated[str, Query(min_length=2)],
) -> list[str]:
    return filter_value_suggestions(field, prefix)


@router.get("/api/filter-options", response_model=list[str])
def get_filter_options(
    field: Literal["medium", "object_type", "source_institution"],
) -> list[str]:
    return filter_values(field)


def _check_warmup_rate_limit(request: Request, timestamps: deque, kind: str) -> None:
    with request.app.state.warmup_rate_lock:
        now = time.monotonic()
        while timestamps and now - timestamps[0] >= WARMUP_WINDOW_SECONDS:
            timestamps.popleft()
        if len(timestamps) >= WARMUP_LIMIT:
            retry_after = max(1, math.ceil(WARMUP_WINDOW_SECONDS - (now - timestamps[0])))
            raise HTTPException(
                status_code=429,
                detail=f"{kind} warmup rate limit exceeded",
                headers={"Retry-After": str(retry_after)},
            )
        timestamps.append(now)


@router.post("/api/warmup-image", status_code=204)
def warmup_image(request: Request) -> Response:
    _check_warmup_rate_limit(request, request.app.state.warmup_requests, "Image")
    request.app.state.encoder.warmup_image()
    return Response(status_code=204)


@router.post("/api/warmup-text", status_code=204)
def warmup_text(request: Request) -> Response:
    _check_warmup_rate_limit(request, request.app.state.text_warmup_requests, "Text")
    request.app.state.encoder.warmup_text()
    return Response(status_code=204)


@router.get("/search", response_model=list[SearchResponse])
def search(
    request: Request,
    q: Annotated[str, Query(min_length=1)],
    k: Annotated[int, Query(ge=1, le=100)] = 24,
    source_category: SourceCategory | None = None,
    date_from: Annotated[int | None, Query(ge=1, le=9999)] = None,
    date_to: Annotated[int | None, Query(ge=1, le=9999)] = None,
    medium: Annotated[list[str] | None, Query()] = None,
    object_type: Annotated[list[str] | None, Query()] = None,
    source_institution: Annotated[list[str] | None, Query()] = None,
) -> list[SearchResponse]:
    if not q.strip():
        raise HTTPException(status_code=400, detail="q cannot be empty")
    _validate_date_filter(date_from, date_to)
    normalized_medium = _normalize_medium_filters(medium)
    normalized_object_type = _normalize_metadata_filters(object_type, "object_type")
    institutions = _validate_source_institutions(source_institution)

    encoder = request.app.state.encoder
    text_embedding = encoder.get_text_embedding(encoder.model, encoder.processor, q)[0]
    matches = _search_matches(
        text_embedding.tolist(),
        k,
        request.app.state.search_index,
        source_category,
        date_from,
        date_to,
        normalized_medium,
        normalized_object_type,
        institutions,
    )
    return [_to_response(match) for match in matches]


@router.post("/gallery/random", response_model=list[ArtworkResponse])
def random_gallery(
    body: RandomGalleryRequest,
    k: Annotated[int, Query(ge=1, le=100)] = 100,
    source_category: SourceCategory | None = None,
    date_from: Annotated[int | None, Query(ge=1, le=9999)] = None,
    date_to: Annotated[int | None, Query(ge=1, le=9999)] = None,
    medium: Annotated[list[str] | None, Query()] = None,
    object_type: Annotated[list[str] | None, Query()] = None,
    source_institution: Annotated[list[str] | None, Query()] = None,
) -> list[ArtworkResponse]:
    _validate_date_filter(date_from, date_to)
    candidate_ids = search_candidate_ids(
        source_category,
        date_from,
        date_to,
        _normalize_medium_filters(medium),
        _normalize_metadata_filters(object_type, "object_type"),
        _validate_source_institutions(source_institution),
    )
    return [
        ArtworkResponse(**dict(row))
        for row in random_image_rows(k, set(body.exclude_ids), candidate_ids)
    ]


@router.post("/search/image", response_model=list[SearchResponse])
async def search_by_image(
    request: Request,
    file: UploadFile = File(...),
    k: Annotated[int, Query(ge=1, le=100)] = 24,
    source_category: SourceCategory | None = None,
    date_from: Annotated[int | None, Query(ge=1, le=9999)] = None,
    date_to: Annotated[int | None, Query(ge=1, le=9999)] = None,
    medium: Annotated[list[str] | None, Query()] = None,
    object_type: Annotated[list[str] | None, Query()] = None,
    source_institution: Annotated[list[str] | None, Query()] = None,
) -> list[SearchResponse]:
    _validate_date_filter(date_from, date_to)
    normalized_medium = _normalize_medium_filters(medium)
    normalized_object_type = _normalize_metadata_filters(object_type, "object_type")
    institutions = _validate_source_institutions(source_institution)
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=415,
            detail="file must be an image",
        )

    try:
        await file.seek(0)
        image = prepare_image_for_search(file.file)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise HTTPException(
            status_code=400,
            detail="file is not a valid image",
        ) from error

    encoder = request.app.state.encoder
    image_embedding = encoder.get_image_embedding(encoder.model, encoder.processor, image)[0]
    matches = _search_matches(
        image_embedding.tolist(),
        k,
        request.app.state.search_index,
        source_category,
        date_from,
        date_to,
        normalized_medium,
        normalized_object_type,
        institutions,
    )
    return [_to_response(match) for match in matches]


def _validate_date_filter(date_from: int | None, date_to: int | None) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="date_from must not be later than date_to",
        )


def _normalize_medium_filters(values: list[str] | None) -> list[str] | None:
    try:
        return normalize_medium_categories(values)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _normalize_metadata_filters(
    values: list[str] | None, name: str
) -> list[str] | None:
    if values is None:
        return None
    normalized_values = []
    for value in values:
        normalized = normalize_filter_value(value)
        if normalized is None:
            raise HTTPException(status_code=422, detail=f"{name} must not be empty")
        if normalized not in normalized_values:
            normalized_values.append(normalized)
    return normalized_values or None


def _validate_source_institutions(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    if any(not value.strip() for value in values):
        raise HTTPException(status_code=422, detail="source_institution must not be empty")
    return list(dict.fromkeys(value.strip() for value in values)) or None


def _search_matches(
    embedding: list[float],
    k: int,
    indexes: dict[int, SearchIndex],
    source_category: SourceCategory | None,
    date_from: int | None,
    date_to: int | None,
    medium: list[str] | None,
    object_type: list[str] | None,
    source_institution: list[str] | None = None,
) -> list[SearchMatch]:
    if all(
        value is None
        for value in (
            source_category,
            date_from,
            date_to,
            medium,
            object_type,
            source_institution,
        )
    ):
        return search_index(embedding, k, indexes)
    allowed_ids = search_candidate_ids(
        source_category,
        date_from,
        date_to,
        medium,
        object_type,
        source_institution,
    )
    return search_index(embedding, k, indexes, allowed_ids)


def _to_response(match: SearchMatch) -> SearchResponse:
    return SearchResponse(
        id=match.id,
        title=match.title,
        artist=match.artist,
        date=match.date,
        image_url=match.image_url,
        thumbnail_url=match.thumbnail_url,
        thumbnail_width=match.thumbnail_width,
        thumbnail_height=match.thumbnail_height,
        met_page_url=match.met_page_url,
        credit_line=match.credit_line,
        museum=match.museum,
        object_name=match.object_name,
        medium=match.medium,
        dimensions=match.dimensions,
        height=match.height,
        width=match.width,
        department=match.department,
        classification=match.classification,
        culture=match.culture,
        period=match.period,
        dynasty=match.dynasty,
        reign=match.reign,
        country=match.country,
        accession_number=match.accession_number,
        is_public_domain=match.is_public_domain,
        score=match.score,
    )
