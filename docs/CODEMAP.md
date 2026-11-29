# Code map

New to the project? Start with [Start here](./START_HERE.md) for a suggested
reading order, glossary, and explanation of golden searches. This file is a
reference for the current source tree; the
[architecture review](./ARCHITECTURE_REVIEW.md) is a historical audit.

This map covers the repository's Python and HTML source files, including tests.
An **embedding** is a list of numbers representing the meaning of text or an
image; the search compares these lists to find similar images.

## Website and startup

- [index.html](../index.html) contains the page, its styles, and its JavaScript, and sends search and image-warmup requests to `web.py`.
- [web.py](../web.py) serves the page and API, starts the encoder and search index through `app/bootstrap.py` and `app/search_snapshot.py`, and calls the image and search services for requests.
- [app/bootstrap.py](../app/bootstrap.py) initializes the database and chooses an encoder using `app/config.py`, `app/db/sqlite.py`, `app/services/onnx_encoder.py`, and `app/services/embedding_service.py`.
- [app/config.py](../app/config.py) reads environment settings used by `app/bootstrap.py`, `app/db/sqlite.py`, `app/search_snapshot.py`, `app/web_search.py`, and `scripts/export_onnx.py`.
- [app/startup_log.py](../app/startup_log.py) prints elapsed-time messages for `web.py` and `app/services/onnx_encoder.py`.
- [app/__init__.py](../app/__init__.py) marks `app` as a Python package so the other files can import its modules.

## Search and image processing

- [app/web_search.py](../app/web_search.py) loads or searches the in-memory image-vector index and fetches matching details using `app/db/sqlite.py`, `app/config.py`, and `app/services/search_service.py`.
- [app/search_snapshot.py](../app/search_snapshot.py) creates and checks the precomputed search files using `app/web_search.py` and the model settings in `app/config.py`, and is used by `web.py` and `prepare_search_snapshot.py`.
- [app/services/onnx_encoder.py](../app/services/onnx_encoder.py) turns text and images into embeddings with ONNX Runtime, loads the image model on demand, and logs through `app/startup_log.py`; `app/bootstrap.py` selects it for the web app.
- [app/services/embedding_service.py](../app/services/embedding_service.py) downloads images and uses PyTorch CLIP to create embeddings for `app/bootstrap.py`, ingestion, and the offline `scripts/`.
- [app/services/image_service.py](../app/services/image_service.py) opens and limits the size of an uploaded image for `web.py`.
- [app/services/search_service.py](../app/services/search_service.py) provides vector normalization used by `app/web_search.py`.
- [app/services/__init__.py](../app/services/__init__.py) marks the services folder as a Python package for imports from `web.py`, `app/bootstrap.py`, and other modules.

## Database and data models

- [app/db/sqlite.py](../app/db/sqlite.py) creates, reads, and updates the SQLite database using `app/config.py` and `app/domain/models.py`, and serves the search and ingestion code.
- [app/db/__init__.py](../app/db/__init__.py) marks the database folder as a Python package so other files can import `app/db/sqlite.py`.
- [app/domain/models.py](../app/domain/models.py) defines shared image records and source types used by the scrapers, database, and storage service.
- [app/domain/__init__.py](../app/domain/__init__.py) marks the domain folder as a Python package so other files can import `app/domain/models.py`.

## Collecting and saving images

- [scrape.py](../scrape.py) is the generic API collection command and passes discoveries from `app/scraping/api.py` to `app/services/ingestion_service.py`.
- [met_scrape.py](../met_scrape.py) collects Metropolitan Museum images with `app/scraping/met.py`, tracks progress with `app/db/sqlite.py`, and passes images to the ingestion service.
- [cleveland_scrape.py](../cleveland_scrape.py) collects Cleveland Museum images with `app/scraping/cleveland.py`, tracks progress with `app/db/sqlite.py`, and passes images to the ingestion service.
- [backfill_met_metadata.py](../backfill_met_metadata.py) fills in metadata for existing Met records using `app/scraping/met.py` and `app/db/sqlite.py`.
- [app/scraping/api.py](../app/scraping/api.py) reads image records from a generic JSON API and creates records defined in `app/scraping/models.py` for `scrape.py`.
- [app/scraping/cleveland.py](../app/scraping/cleveland.py) reads artwork data from the Cleveland Museum API and creates records from `app/scraping/models.py` for `cleveland_scrape.py`.
- [app/scraping/met.py](../app/scraping/met.py) reads artwork data from the Met API and creates records from `app/scraping/models.py` for `met_scrape.py` and `backfill_met_metadata.py`.
- [app/scraping/models.py](../app/scraping/models.py) supplies scraper-facing aliases for the shared records in `app/domain/models.py`, which the scraper and ingestion files use.
- [app/scraping/__init__.py](../app/scraping/__init__.py) marks the scraper folder as a Python package so the collection commands can import its adapters.
- [app/services/ingestion_service.py](../app/services/ingestion_service.py) skips known images, downloads and embeds new ones through `app/services/embedding_service.py`, and saves them through `app/services/storage_service.py`.
- [app/services/storage_service.py](../app/services/storage_service.py) converts image records from `app/domain/models.py` into database inserts handled by `app/db/sqlite.py`.

## Preparation and measurement scripts

- [prepare_search_snapshot.py](../prepare_search_snapshot.py) starts snapshot creation using the database setting in `app/config.py` and `app/search_snapshot.py`.
- [scripts/export_onnx.py](../scripts/export_onnx.py) exports CLIP text and image models and their supporting files using `app/config.py`; `app/services/onnx_encoder.py` later loads the exported files.
- [scripts/baseline.py](../scripts/baseline.py) records PyTorch query embeddings and matching IDs using `scripts/test_queries.py`, `scripts/_common.py`, and the application's encoder and snapshot code.
- [scripts/compare_encoders.py](../scripts/compare_encoders.py) compares PyTorch and ONNX embeddings, search results, and timings using `scripts/test_queries.py`, `scripts/_common.py`, and the application's encoder and snapshot code.
- [scripts/measure_server.py](../scripts/measure_server.py) starts `web.py` in a separate process and measures startup, memory, and searches using queries from `scripts/test_queries.py` and paths from `scripts/_common.py`.
- [scripts/test_queries.py](../scripts/test_queries.py) supplies example queries to `scripts/baseline.py`, `scripts/compare_encoders.py`, and `scripts/measure_server.py`.
- [scripts/_common.py](../scripts/_common.py) supplies shared paths and a ranking helper to the baseline, comparison, and measurement scripts.

## Tests

- [tests/test_api_scraper.py](../tests/test_api_scraper.py) checks generic API discovery in `app/scraping/api.py`.
- [tests/test_backfill_met_metadata.py](../tests/test_backfill_met_metadata.py) checks `backfill_met_metadata.py` and its database updates.
- [tests/test_bootstrap.py](../tests/test_bootstrap.py) checks that `app/bootstrap.py` initializes the local database, and skips it in snapshot mode.
- [tests/test_cleveland_scraper.py](../tests/test_cleveland_scraper.py) checks the Cleveland adapter in `app/scraping/cleveland.py`.
- [tests/test_db.py](../tests/test_db.py) checks storage, migrations, and progress in `app/db/sqlite.py`.
- [tests/golden_search.py](../tests/golden_search.py) is a command (not a test) that records or verifies the real app's HTTP search results (235 cases) against `tests/golden/search_golden.json`, using the local `onnx_model/` and `search_snapshot/`.
- [tests/test_golden_search.py](../tests/test_golden_search.py) runs that verification as a test; it is skipped when the local model or snapshot folders are missing.
- [tests/test_image_service.py](../tests/test_image_service.py) checks upload preparation in `app/services/image_service.py`.
- [tests/test_ingestion_service.py](../tests/test_ingestion_service.py) checks image ingestion in `app/services/ingestion_service.py` with `app/bootstrap.py` and shared image records.
- [tests/test_met_scraper.py](../tests/test_met_scraper.py) checks the Met adapter in `app/scraping/met.py`.
- [tests/test_onnx_encoder.py](../tests/test_onnx_encoder.py) checks `app/services/onnx_encoder.py` and the model-matching check in `app/search_snapshot.py`.
- [tests/test_scrape_entrypoint.py](../tests/test_scrape_entrypoint.py) checks command behavior in `scrape.py` and `met_scrape.py`.
- [tests/test_search_invariants.py](../tests/test_search_invariants.py) checks the in-memory index (shape, types, unit length), that search returns `k` best-first results, and that snapshot IDs match metadata rows, including the local snapshot when present. Its presence does not prove it is deployed.
- [tests/test_search_service.py](../tests/test_search_service.py) checks normalization in `app/services/search_service.py`.
- [tests/test_web.py](../tests/test_web.py) checks the routes in `web.py` with a substitute encoder from `app/bootstrap.py`.
- [tests/test_web_search.py](../tests/test_web_search.py) checks `app/web_search.py` and `app/search_snapshot.py` against the database code in `app/db/sqlite.py`.

## Packaging files

- [Dockerfile](../Dockerfile) builds the web container from `requirements.txt`, `web.py`, `index.html`, the `app` package, and the generated model and snapshot files.
- [requirements.txt](../requirements.txt) lists the web dependencies installed by `Dockerfile` and included by `requirements-dev.txt`.
- [requirements-dev.txt](../requirements-dev.txt) adds development dependencies to `requirements.txt` for tests, ingestion, and the preparation scripts.
- [pyproject.toml](../pyproject.toml) configures `pytest` (so plain `pytest` finds the `app` package) and the `ruff` style checker.

## How one text search works

Before a request, `web.py` starts the configured encoder through
`app/bootstrap.py` and loads the search index from `app/search_snapshot.py`
when a snapshot is configured, or from the database through `app/web_search.py`
otherwise.

1. In `index.html`, the visitor types a description and presses **Search**;
   the page sends a `GET /search` request to `web.py`.
2. `web.py` rejects a blank query and asks the selected encoder to turn the
   text into an embedding.
3. In the ONNX configuration, `app/services/onnx_encoder.py` tokenizes the
   text, runs the text model, and normalizes the vector; it reuses a cached
   result for a repeated query.
4. `app/web_search.py` normalizes the query, compares it with the stored
   image vectors, orders matches by similarity, and asks `app/db/sqlite.py`
   for a connection to fetch details for the matching IDs.
5. `web.py` returns the matches as JSON, and `index.html` displays their
   images, details, and links.

The local default can instead select the PyTorch encoder in
`app/services/embedding_service.py`; the search and display steps stay the
same.

## How one photo search works

1. In `index.html`, the visitor clicks **Choose image**; the file picker
   opens and the page also sends one background `POST /api/warmup-image`
   request per page view, showing a preparation hint while it waits.
2. `web.py` rate-limits the warmup and asks the selected encoder to prepare
   image search; with ONNX, `app/services/onnx_encoder.py` loads the image
   model once under a lock, or reuses it if it is already loaded.
3. The visitor chooses a file and presses **Search**; `index.html` sends it
   to `POST /search/image` without waiting for the background request.
4. `web.py` checks the upload, then `app/services/image_service.py` opens
   the image and reduces its size if necessary.
5. The selected encoder creates an image embedding; the ONNX encoder applies
   its image preprocessing and waits for the image model if it is still
   loading.
6. `app/web_search.py` ranks the stored image vectors and retrieves details
   through the database connection, then `web.py` returns JSON and
   `index.html` displays the results.

Warmup is an optimization, not a requirement for uploading: if it fails or
the upload reaches another server instance, that instance can still load its
image model when it handles the search.
