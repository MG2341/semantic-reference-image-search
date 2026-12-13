# Code map

New to the project? Start with [Start here](./START_HERE.md) for a suggested
reading order, glossary, and explanation of golden searches. This file is a
reference for the current source tree; the
[architecture review](./ARCHITECTURE_REVIEW.md) is a historical audit.

This map covers the repository's application source files, including tests.
An **embedding** is a list of numbers representing the meaning of text or an
image; the search compares these lists to find similar images.

## Website and startup

- [frontend/index.html](../frontend/index.html) contains the page markup; [styles.css](../frontend/styles.css) styles it and [app.js](../frontend/app.js) sends search and image-warmup requests to `web.py`.
- [web.py](../web.py) serves the page, registers the API, and starts the encoder and search index through `backend/bootstrap.py` and `backend/search/search_snapshot.py`.
- [frontend/gallery.js](../frontend/gallery.js) renders result cards; `frontend/app.js` handles searches, paging state, and the artwork viewer.
- [scripts/backfill_thumbnail_dimensions.py](../scripts/backfill_thumbnail_dimensions.py) records thumbnail pixel dimensions in the full SQLite database for stable gallery layout.
- [backend/api/routes.py](../backend/api/routes.py) handles API requests and calls the image and search services; [schemas.py](../backend/api/schemas.py) defines the search response.
- [backend/api/image_proxy.py](../backend/api/image_proxy.py) fetches artwork images from allowed museum hosts for `/api/image-proxy`; [backend/domain/image_hosts.py](../backend/domain/image_hosts.py) lists those hosts.
- [frontend/analysis/](../frontend/analysis/README.md) is the image adjustment framework: a filter base class with slider metadata, a registry and pipeline, a WebGL display renderer, and a panel. The exposure filter is wired into the artwork viewer; the histogram is still a contract.
- [backend/bootstrap.py](../backend/bootstrap.py) initializes the database and chooses an encoder using `backend/config.py`, `backend/storage/sqlite.py`, and the adapters in `backend/encoders/`.
- [backend/config.py](../backend/config.py) reads environment settings used by `backend/bootstrap.py`, `backend/storage/sqlite.py`, `backend/search/search_snapshot.py`, `backend/search/index.py`, and `scripts/export_onnx.py`.
- [backend/startup_log.py](../backend/startup_log.py) prints elapsed-time messages for `web.py` and `backend/encoders/onnx_encoder.py`.

## Search and image processing

- [backend/search/index.py](../backend/search/index.py) loads or searches the in-memory image-vector index and fetches matching details using `backend/storage/sqlite.py`, `backend/config.py`, and `backend/search/search_service.py`.
- [backend/search/search_snapshot.py](../backend/search/search_snapshot.py) creates and checks the precomputed search files using `backend/search/index.py` and the model settings in `backend/config.py`, and is used by `web.py` and `prepare_search_snapshot.py`.
- [backend/encoders/onnx_encoder.py](../backend/encoders/onnx_encoder.py) turns text and images into embeddings with ONNX Runtime, loads the image model on demand, and logs through `backend/startup_log.py`; `backend/bootstrap.py` selects it for the web app.
- [backend/encoders/torch_encoder.py](../backend/encoders/torch_encoder.py) uses PyTorch CLIP to create embeddings for `backend/bootstrap.py`, ingestion, and the offline `scripts/`.
- [backend/search/image_service.py](../backend/search/image_service.py) opens and limits the size of an uploaded image for the API routes.
- [backend/search/search_service.py](../backend/search/search_service.py) provides vector normalization used by `backend/search/index.py`.

## Database and data models

- [backend/storage/sqlite.py](../backend/storage/sqlite.py) creates, reads, and updates the SQLite database using `backend/config.py` and `backend/domain/models.py`, and serves the search and ingestion code.
- [backend/storage/__init__.py](../backend/storage/__init__.py) marks the storage folder as a Python package.
- [backend/domain/models.py](../backend/domain/models.py) defines shared image records and source types used by the scrapers, database, and storage service.
- [backend/domain/__init__.py](../backend/domain/__init__.py) marks the domain folder as a Python package so other files can import `backend/domain/models.py`.

## Collecting and saving images

- [scripts/scrape.py](../scripts/scrape.py) is the generic API collection command and passes discoveries from `backend/ingestion/api.py` to `backend/ingestion/ingestion_service.py`; [scrape.py](../scrape.py) preserves the original command.
- [scripts/met_scrape.py](../scripts/met_scrape.py) collects Metropolitan Museum images with `backend/ingestion/met.py`, tracks progress with `backend/storage/sqlite.py`, and passes images to the ingestion service; [met_scrape.py](../met_scrape.py) preserves the original command.
- [scripts/cleveland_scrape.py](../scripts/cleveland_scrape.py) collects Cleveland Museum images with `backend/ingestion/cleveland.py`, tracks progress with `backend/storage/sqlite.py`, and passes images to the ingestion service; [cleveland_scrape.py](../cleveland_scrape.py) preserves the original command.
- [scripts/whitney_scrape.py](../scripts/whitney_scrape.py) collects Whitney Museum images with `backend/ingestion/whitney.py`, tracks progress with `backend/storage/sqlite.py`, and passes images to the ingestion service; [whitney_scrape.py](../whitney_scrape.py) preserves the original command.
- [scripts/backfill_met_metadata.py](../scripts/backfill_met_metadata.py) fills in metadata for existing Met records using `backend/ingestion/met.py` and `backend/storage/sqlite.py`; [backfill_met_metadata.py](../backfill_met_metadata.py) preserves the original command.
- [backend/ingestion/api.py](../backend/ingestion/api.py) reads image records from a generic JSON API and creates records defined in `backend/ingestion/models.py` for `scripts/scrape.py`.
- [backend/ingestion/cleveland.py](../backend/ingestion/cleveland.py) reads artwork data from the Cleveland Museum API and creates records from `backend/ingestion/models.py` for `scripts/cleveland_scrape.py`.
- [backend/ingestion/met.py](../backend/ingestion/met.py) reads artwork data from the Met API and creates records from `backend/ingestion/models.py` for `scripts/met_scrape.py` and `scripts/backfill_met_metadata.py`.
- [backend/ingestion/whitney.py](../backend/ingestion/whitney.py) reads artwork data from the Whitney Museum API for `scripts/whitney_scrape.py`.
- [backend/ingestion/models.py](../backend/ingestion/models.py) supplies scraper-facing aliases for the shared records in `backend/domain/models.py`, which the scraper and ingestion files use.
- [backend/ingestion/__init__.py](../backend/ingestion/__init__.py) marks the ingestion folder as a Python package so the collection commands can import its adapters.
- [backend/ingestion/downloader.py](../backend/ingestion/downloader.py) downloads images for ingestion.
- [backend/ingestion/ingestion_service.py](../backend/ingestion/ingestion_service.py) skips known images, downloads them through `backend/ingestion/downloader.py`, embeds them through `backend/encoders/torch_encoder.py`, and saves them through `backend/storage/storage_service.py`.
- [backend/storage/storage_service.py](../backend/storage/storage_service.py) converts image records from `backend/domain/models.py` into database inserts handled by `backend/storage/sqlite.py`.

## Preparation and measurement scripts

- [scripts/prepare_search_snapshot.py](../scripts/prepare_search_snapshot.py) starts snapshot creation using `backend/config.py` and `backend/search/search_snapshot.py`; [prepare_search_snapshot.py](../prepare_search_snapshot.py) preserves the original command.
- [scripts/__init__.py](../scripts/__init__.py) marks the operational tools as a Python package for the compatibility wrapper.
- [scripts/export_onnx.py](../scripts/export_onnx.py) exports CLIP text and image models and their supporting files using `backend/config.py`; `backend/encoders/onnx_encoder.py` later loads the exported files.
- [scripts/baseline.py](../scripts/baseline.py) records PyTorch query embeddings and matching IDs using `scripts/test_queries.py`, `scripts/_common.py`, and the application's encoder and snapshot code.
- [scripts/compare_encoders.py](../scripts/compare_encoders.py) compares PyTorch and ONNX embeddings, search results, and timings using `scripts/test_queries.py`, `scripts/_common.py`, and the application's encoder and snapshot code.
- [scripts/measure_server.py](../scripts/measure_server.py) starts `web.py` in a separate process and measures startup, memory, and searches using queries from `scripts/test_queries.py` and paths from `scripts/_common.py`.
- [scripts/test_queries.py](../scripts/test_queries.py) supplies example queries to `scripts/baseline.py`, `scripts/compare_encoders.py`, and `scripts/measure_server.py`.
- [scripts/_common.py](../scripts/_common.py) supplies shared paths and a ranking helper to the baseline, comparison, and measurement scripts.

## Tests

- [tests/test_api_scraper.py](../tests/test_api_scraper.py) checks generic API discovery in `backend/ingestion/api.py`.
- [tests/test_backfill_met_metadata.py](../tests/test_backfill_met_metadata.py) checks `scripts/backfill_met_metadata.py` and its database updates.
- [tests/test_bootstrap.py](../tests/test_bootstrap.py) checks that `backend/bootstrap.py` initializes the local database, and skips it in snapshot mode.
- [tests/test_cleveland_scraper.py](../tests/test_cleveland_scraper.py) checks the Cleveland adapter in `backend/ingestion/cleveland.py`.
- [tests/test_db.py](../tests/test_db.py) checks storage, migrations, and progress in `backend/storage/sqlite.py`.
- [tests/golden_search.py](../tests/golden_search.py) is a command (not a test) that records or verifies the real app's HTTP search results (235 cases) against `tests/golden/search_golden.json`, using the local `onnx_model/` and `search_snapshot/`.
- [tests/test_golden_search.py](../tests/test_golden_search.py) runs that verification as a test; it is skipped when the local model or snapshot folders are missing.
- [tests/test_image_proxy.py](../tests/test_image_proxy.py) checks the image proxy's URL allowlist, redirect checks, size limit, and error handling.
- [tests/test_image_service.py](../tests/test_image_service.py) checks upload preparation in `backend/search/image_service.py`.
- [tests/test_ingestion_service.py](../tests/test_ingestion_service.py) checks image ingestion in `backend/ingestion/ingestion_service.py` with `backend/bootstrap.py` and shared image records.
- [tests/test_met_scraper.py](../tests/test_met_scraper.py) checks the Met adapter in `backend/ingestion/met.py`.
- [tests/test_onnx_encoder.py](../tests/test_onnx_encoder.py) checks `backend/encoders/onnx_encoder.py` and the model-matching check in `backend/search/search_snapshot.py`.
- [tests/test_scrape_entrypoint.py](../tests/test_scrape_entrypoint.py) checks scraper command behavior and compatibility entry points.
- [tests/test_search_invariants.py](../tests/test_search_invariants.py) checks the in-memory index (shape, types, unit length), that search returns `k` best-first results, and that snapshot IDs match metadata rows, including the local snapshot when present. Its presence does not prove it is deployed.
- [tests/test_search_service.py](../tests/test_search_service.py) checks normalization in `backend/search/search_service.py`.
- [tests/test_web.py](../tests/test_web.py) checks the web app and API routes with a substitute encoder from `backend/bootstrap.py`.
- [tests/test_web_search.py](../tests/test_web_search.py) checks `backend/search/index.py` and `backend/search/search_snapshot.py` against the database code in `backend/storage/sqlite.py`.

## Packaging files

- [Dockerfile](../Dockerfile) builds the web container from `requirements.txt`, `web.py`, `frontend/`, `backend/`, and the generated model and snapshot files.
- [requirements.txt](../requirements.txt) lists the web dependencies installed by `Dockerfile` and included by `requirements-dev.txt`.
- [requirements-dev.txt](../requirements-dev.txt) adds development dependencies to `requirements.txt` for tests, ingestion, and the preparation scripts.
- [pyproject.toml](../pyproject.toml) configures `pytest` (so plain `pytest` finds the `backend` package) and the `ruff` style checker.

## How one text search works

Before a request, `web.py` starts the configured encoder through
`backend/bootstrap.py` and loads the search index from `backend/search/search_snapshot.py`
when a snapshot is configured, or from the database through `backend/search/index.py`
otherwise.

1. In `frontend/index.html`, the visitor types a description and presses **Search**;
   `frontend/app.js` sends a `GET /search` request to `web.py`.
2. `backend/api/routes.py` rejects a blank query and asks the selected encoder to turn the
   text into an embedding.
3. In the ONNX configuration, `backend/encoders/onnx_encoder.py` tokenizes the
   text, runs the text model, and normalizes the vector; it reuses a cached
   result for a repeated query.
4. `backend/search/index.py` normalizes the query, compares it with the stored
   image vectors, orders matches by similarity, and asks `backend/storage/sqlite.py`
   for a connection to fetch details for the matching IDs.
5. The API returns the matches as JSON, and `frontend/app.js` displays their
   images, details, and links.

The local default can instead select the PyTorch encoder in
`backend/encoders/torch_encoder.py`; the search and display steps stay the
same.

## How one photo search works

1. In `frontend/index.html`, the visitor clicks **Choose image**; the file picker
   opens and the page also sends one background `POST /api/warmup-image`
   request per page view, showing a preparation hint while it waits.
2. `backend/api/routes.py` rate-limits the warmup and asks the selected encoder to prepare
   image search; with ONNX, `backend/encoders/onnx_encoder.py` loads the image
   model once under a lock, or reuses it if it is already loaded.
3. The visitor chooses a file and presses **Search**; `frontend/app.js` sends it
   to `POST /search/image` without waiting for the background request.
4. The API checks the upload, then `backend/search/image_service.py` opens
   the image and reduces its size if necessary.
5. The selected encoder creates an image embedding; the ONNX encoder applies
   its image preprocessing and waits for the image model if it is still
   loading.
6. `backend/search/index.py` ranks the stored image vectors and retrieves details
   through the database connection, then the API returns JSON and
   `frontend/app.js` displays the results.

Warmup is an optimization, not a requirement for uploading: if it fails or
the upload reaches another server instance, that instance can still load its
image model when it handles the search.

## How an artwork image is shown

1. The visitor selects a thumbnail; `frontend/gallery.js` reports the artwork to
   `frontend/artwork-viewer.js`, which opens the dialog.
2. The viewer loads the full-resolution image through
   `GET /api/image-proxy?url=...`. `backend/api/image_proxy.py` checks the URL
   against `backend/domain/image_hosts.py`, downloads the image from the
   museum, and returns it from our own domain.
3. Returning the image from our domain lets the browser read its pixels, which
   museum image servers otherwise block for websites they do not allow.
4. While the proxied image is loading, the viewer creates a `FilterPipeline`
   from `frontend/analysis/` and opens the Adjustments panel. The panel builds
   one slider per registered filter; only exposure is registered today.
5. Once the image is loaded, `frontend/analysis/rendering/image-renderer.js`
   uploads it as a WebGL texture. Moving a slider re-renders the canvas with the
   same shader; the canvas covers the `<img>` only while a filter is active, so
   the original image and fallbacks keep working.
6. If the proxy fails, the viewer loads the stored image URL directly; if that
   also fails, it shows the thumbnail with a note. Those images are cross-origin
   and cannot be filtered, so the Adjustments panel stays disabled.

