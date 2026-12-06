from __future__ import annotations

import math
import time
from collections import deque
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from PIL import Image

from backend.api.schemas import ArtworkResponse, RandomGalleryRequest, SearchResponse
from backend.search.image_service import prepare_image_for_search
from backend.search.index import SearchMatch, search_index
from backend.storage.sqlite import random_image_rows

router = APIRouter()

WARMUP_LIMIT = 30
WARMUP_WINDOW_SECONDS = 60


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
) -> list[SearchResponse]:
    if not q.strip():
        raise HTTPException(status_code=400, detail="q cannot be empty")

    encoder = request.app.state.encoder
    text_embedding = encoder.get_text_embedding(encoder.model, encoder.processor, q)[0]
    matches = search_index(text_embedding.tolist(), k, request.app.state.search_index)
    return [_to_response(match) for match in matches]


@router.post("/gallery/random", response_model=list[ArtworkResponse])
def random_gallery(
    body: RandomGalleryRequest,
    k: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[ArtworkResponse]:
    return [
        ArtworkResponse(**dict(row))
        for row in random_image_rows(k, set(body.exclude_ids))
    ]


@router.post("/search/image", response_model=list[SearchResponse])
async def search_by_image(
    request: Request,
    file: UploadFile = File(...),
    k: Annotated[int, Query(ge=1, le=100)] = 24,
) -> list[SearchResponse]:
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
    matches = search_index(image_embedding.tolist(), k, request.app.state.search_index)
    return [_to_response(match) for match in matches]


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
