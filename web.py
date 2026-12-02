from __future__ import annotations

# Must stay first: its timer starts at import, so the "libraries imported" log
# line below includes the time spent importing everything else.
from app.startup_log import log  # isort: skip

import math
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel

from app.bootstrap import initialize_database, load_encoder
from app.config import SEARCH_SNAPSHOT_DIR
from app.search_snapshot import check_model_matches_snapshot, load_snapshot
from app.services.image_service import prepare_image_for_search
from app.web_search import SearchMatch, load_search_index, search_index

log("libraries imported")

WARMUP_LIMIT = 30
WARMUP_WINDOW_SECONDS = 60


class SearchResponse(BaseModel):
    id: int
    title: str | None
    artist: str | None
    date: str | None
    image_url: str
    thumbnail_url: str | None
    met_page_url: str | None
    credit_line: str | None
    object_name: str | None
    museum: str | None
    medium: str | None
    dimensions: str | None
    height: str | None
    width: str | None
    department: str | None
    classification: str | None
    culture: str | None
    period: str | None
    dynasty: str | None
    reign: str | None
    country: str | None
    accession_number: str | None
    is_public_domain: bool | None
    score: float


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    app.state.encoder = load_encoder()
    app.state.warmup_requests = deque()
    app.state.text_warmup_requests = deque()
    app.state.warmup_rate_lock = threading.Lock()
    print("Loading search embeddings...", flush=True)
    app.state.search_index = (
        load_snapshot(Path(SEARCH_SNAPSHOT_DIR))
        if SEARCH_SNAPSHOT_DIR
        else load_search_index()
    )
    if SEARCH_SNAPSHOT_DIR and app.state.encoder.manifest:
        check_model_matches_snapshot(Path(SEARCH_SNAPSHOT_DIR), app.state.encoder.manifest)
    log("data loaded")
    yield


app = FastAPI(title="Semantic Reference Image Search", lifespan=lifespan)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"), media_type="text/html")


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


@app.post("/api/warmup-image", status_code=204)
def warmup_image(request: Request) -> Response:
    _check_warmup_rate_limit(request, request.app.state.warmup_requests, "Image")
    request.app.state.encoder.warmup_image()
    return Response(status_code=204)


@app.post("/api/warmup-text", status_code=204)
def warmup_text(request: Request) -> Response:
    _check_warmup_rate_limit(request, request.app.state.text_warmup_requests, "Text")
    request.app.state.encoder.warmup_text()
    return Response(status_code=204)


@app.get("/search", response_model=list[SearchResponse])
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


@app.post("/search/image", response_model=list[SearchResponse])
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
