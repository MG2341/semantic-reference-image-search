from __future__ import annotations

# Must stay first: its timer starts at import, so the "libraries imported" log
# line below includes the time spent importing everything else.
from backend.startup_log import log  # isort: skip

import threading
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import router
from backend.bootstrap import initialize_database, load_encoder
from backend.config import SEARCH_SNAPSHOT_DIR
from backend.search.index import load_search_index
from backend.search.search_snapshot import check_model_matches_snapshot, load_snapshot

log("libraries imported")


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
FRONTEND_DIR = Path(__file__).parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
app.include_router(router)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html")
