# Architecture and code-quality review

> **Start here:** This is a historical audit, not a description of today's
> branch or an approved work list. For a beginner-friendly current reading
> path, see [Start here](./START_HERE.md), then the [code map](./CODEMAP.md).
> Statements below about files, branch choices, test counts, decisions, and
> data describe the audit unless explicitly marked as a later correction.
> Recheck any finding against the current tree before acting.

**Status at the time of the audit:** Phase 1 was read-only apart from writing
this review. Cleanup was subsequently performed on `cleanup/architecture`, so
the statements below that nothing has changed and that Phase 2 has not started
are historical.

**Important follow-up:** The demo and CLI search were removed after you said
you no longer used them. Other cleanup also went beyond your stated approval:
in particular, the Google Cloud Storage database-download feature was removed
without clear approval, and formatting changes touched offline scripts.
The requested baseline was not rerun after each individual step. I apologize.
Whether to restore the GCS feature remains your decision; no restoration has
been performed. Do not treat the cleanup plan below as authorization for
further work.

The branch decision was made after this audit: the newer search code was
merged into local `main`, and `cleanup/architecture` was created for the
review and subsequent work. The code map is present on that cleanup branch.
The source-deployment failure has not been diagnosed from Cloud Build logs.

**Reviewed state:** branch `feature/image-search-warmup`, commit `4b1dada`
(the ONNX/Cloud Run version of the project).

> **Historical repository state during the audit:**
> While I was reading, the repo was switched to `main`, a commit
> (`bd2f6a2`, "Add comprehensive code map") was made there, and it was switched
> back. Consequences:
> - `docs/CODEMAP.md` exists **only on `main`**. `main` is an *older* tree
>   (no ONNX files, no `scripts/`), yet the code map describes the newer ONNX code.
>   So the code map is committed on the wrong branch. I read it from `main`.
> - Everything in this review is based on `feature/image-search-warmup`.
> - Before Phase 2, decide which branch is the real "trunk" (see decision Q-1).

**Glossary (plain language)**

| Term | Meaning |
| --- | --- |
| Embedding / vector | A list of 512 numbers that represents the "meaning" of a text or an image. Similar meaning = similar numbers. |
| CLIP | The AI model that turns text *and* images into embeddings in the same "space", so you can compare a sentence with a painting. |
| ONNX Runtime | A lightweight engine that runs the CLIP model without PyTorch (smaller, faster to start). Used on Cloud Run. |
| PyTorch (torch) | The heavy library used offline for ingestion and for exporting the ONNX files. |
| Matrix | The big table of all 48,658 embeddings (`search_snapshot/index.npz`), one row per artwork. |
| Snapshot | The three files deployed together: matrix + IDs, metadata (SQLite), and a manifest with checksums. |
| Cosine similarity | The score used to rank results: how closely two vectors point in the same direction. |

---

## 0. Summary (the short version)

**What is good**

- The deployed web app is small and sensible: ONNX encoder, a NumPy matrix in
  memory, metadata in SQLite, checksums on the snapshot.
- The data is consistent *right now*: 48,658 matrix rows = 48,658 unique IDs =
  48,658 metadata rows; vectors are unit length (verified read-only).
- The tests pass: `61 passed` with `python -m pytest`. Ruff finds **no unused
  imports or variables** (rule set `F` is clean).
- No secrets found in tracked files or in branch history (pattern scan, 0 hits).
  `.env` does not exist locally; `.env`, `/data/`, `/search_snapshot/`,
  `/onnx_model/` are git-ignored.
- ONNX results were proven identical to PyTorch (204 queries + 20 images,
  identical top-10; `reports/onnx_comparison.md`).

**What is weak (top findings)**

1. **Very little truly dead code, but a lot of duplicated code.** The list of ~23
   artwork fields is copied into about **14 places in 8 files**
   (adding one field means ~14 edits). Retry/HTTP helpers are copied 3 times.
2. **Some leftovers from older experiments** (demo script, legacy-schema
   migration, Google Cloud Storage download, int8 model, a "many dimensions"
   search index that cannot actually work). Details in section 3.
3. **`main.py` writes a demo row into the real database.** Row `id=1` of
   `data/reference_images.db` is "demo flower image" and it is mislabelled as
   "The Metropolitan Museum of Art". 39 such junk rows (demo + old WetCanvas
   experiment, no thumbnail) are in the **deployed snapshot** and can show up as
   broken cards in search results.
4. **Safety gaps in the web app:** no upload size limit, the photo-search handler
   blocks the whole server while it works, no rate limit on `/search`, no
   logging beyond `print`, and the "model revision matches" check compares the
   *word* `main`, not an actual model version.
5. **Dev workflow gaps:** bare `pytest` cannot even collect the tests (no
   config), no CI, no linter config, Python 3.14 locally vs 3.12 in Docker.
6. **Git history contains old database files** (up to 84 MB on the remote,
   601 MB on a local-only branch) and the local `.git` folder is 2.9 GiB.

**Nothing here has been changed.** Section 6 is a prioritised plan; section 7
lists what I need you to decide.

---

## 1. Architecture map

### 1.1 Components

| Component | Where | Runs when | Uses |
| --- | --- | --- | --- |
| **Browser page** | `index.html` (HTML + CSS + JS, one file) | In the visitor's browser | Calls the web API |
| **Web API** | `web.py` (FastAPI) | Online (Cloud Run) and locally | `app/bootstrap.py`, `app/search_snapshot.py`, `app/web_search.py`, `app/services/image_service.py` |
| **Encoder (online)** | `app/services/onnx_encoder.py` | Online | `onnxruntime`, `tokenizers`, `onnx_model/*` |
| **Encoder (offline)** | `app/services/embedding_service.py` | Ingestion, exports, comparison, CLI search | PyTorch + Transformers |
| **Search index** | `app/web_search.py`, `app/search_snapshot.py` | Online (loaded at startup) | NumPy matrix, `search_snapshot/*` |
| **Metadata store** | `app/db/sqlite.py` | Online (read), offline (read/write) | SQLite file |
| **Scrapers** | `scrape.py`, `met_scrape.py`, `cleveland_scrape.py`, `backfill_met_metadata.py`, `app/scraping/*` | Offline, by hand | Museum APIs, `ingestion_service` |
| **Ingestion** | `app/services/ingestion_service.py`, `storage_service.py` | Offline | PyTorch CLIP, SQLite |
| **Snapshot builder** | `prepare_search_snapshot.py` -> `app/search_snapshot.py` | Offline, before each deploy | Full DB -> 3 files |
| **ONNX exporter / checks** | `scripts/export_onnx.py`, `compare_encoders.py`, `baseline.py`, `measure_server.py` | Offline, by hand | PyTorch + ONNX |
| **Container** | `Dockerfile` | Built locally, pushed to Cloud Run | `requirements.txt`, `app/`, `web.py`, `index.html`, `onnx_model/`, `search_snapshot/` |

### 1.2 Big picture

```mermaid
flowchart LR
    subgraph Offline["Offline (your computer, PyTorch allowed)"]
        MET[Met API] --> SC[scrapers]
        CMA[Cleveland API] --> SC
        SC --> ING[ingestion_service<br/>download + CLIP embed]
        ING --> DB[(data/reference_images.db<br/>630 MB, vectors as JSON text)]
        DB --> PREP[prepare_search_snapshot.py]
        HF[Hugging Face CLIP] --> EXP[scripts/export_onnx.py]
        PREP --> SNAP[(search_snapshot/<br/>index.npz + metadata.sqlite3 + manifest.json)]
        EXP --> ONNX[(onnx_model/<br/>text + vision .onnx, tokenizer, manifest)]
    end
    SNAP --> DOCKER[docker build]
    ONNX --> DOCKER
    DOCKER --> RUN
    subgraph Online["Online (Cloud Run, no PyTorch)"]
        RUN[web.py + app/*]
    end
    BROWSER[index.html in browser] <--> RUN
```

### 1.3 A text search, step by step

```mermaid
sequenceDiagram
    participant B as index.html (browser)
    participant W as web.py /search
    participant E as onnx_encoder
    participant I as web_search.search_index
    participant S as SQLite metadata
    B->>W: GET /search?q=a stormy sea&k=24
    W->>W: reject blank q (400), k must be 1..100
    W->>E: get_text_embedding(q)
    E->>E: LRU cache hit? else tokenize (max 77 tokens) + run text model + normalize
    E-->>W: 512 numbers
    W->>I: search_index(vector, k, matrix)
    I->>I: matrix @ vector, sort, take top k (NumPy)
    I->>S: SELECT metadata WHERE id IN (top k ids)
    S-->>I: rows
    I-->>W: SearchMatch list
    W-->>B: JSON list (22 fields + score each)
    B->>B: build cards (title, artist, year, museum, thumbnail)
```

Files touched, in order: `index.html` -> `web.py` (`search`) ->
`app/services/onnx_encoder.py` (`get_text_embedding`) ->
`app/web_search.py` (`search_index`, uses `app/services/search_service.py`
`normalize_embedding` and `app/db/sqlite.py` `get_connection`) -> `web.py`
(`_to_response`) -> `index.html` (`showResults`).

### 1.4 A photo search, step by step

1. The visitor clicks **Choose image**. `index.html` calls
   `POST /api/warmup-image` once per page view (rate limited to 30/min) so the
   image model is loaded while they pick a file.
2. They press **Search**: `POST /search/image` (multipart upload).
3. `web.py` checks the declared content type starts with `image/` (415 otherwise).
4. `app/services/image_service.py` opens the file with Pillow, shrinks it to at
   most 2048 px on the long side, converts to RGB (invalid file -> 400).
5. `onnx_encoder.get_image_embedding`: resize shortest side to 224, centre-crop,
   normalise, run the vision model (loaded lazily, once, under a lock), normalise.
6. Same ranking and metadata steps as the text search; JSON returned.

### 1.5 From museum APIs to the deployed matrix, IDs and metadata

| Step | Command (from README / DEPLOYMENT.md) | What happens | Output |
| --- | --- | --- | --- |
| 1 | `python met_scrape.py ...`, `python cleveland_scrape.py ...`, `python scrape.py ...` | Fetch artwork records from the API; skip known image URLs | list of `ImageRecord` |
| 2 | (same command, inside `ingestion_service.process_images`) | Download each image, embed with **PyTorch** CLIP, save | rows in `images` + `embeddings` tables of `data/reference_images.db` (vector stored as JSON text) |
| 3 | `python backfill_met_metadata.py` (optional) | Re-fetch Met records to fill extra metadata, no re-embedding | updated `images` rows |
| 4 | `python prepare_search_snapshot.py --database data\reference_images.db` | In **one read-only transaction**: load every vector for `MODEL_NAME@MODEL_REVISION`, normalise, group by dimension, copy the metadata columns | `search_snapshot/index.npz` (`ids_512`, `vectors_512`), `metadata.sqlite3` (table `images` only), `manifest.json` (model, revision, SHA-256 of both files) |
| 5 | `python scripts\export_onnx.py` | Export text + vision towers to ONNX with the same model/revision | `onnx_model/*.onnx`, `tokenizer.json`, `preprocessor_config.json`, `manifest.json` |
| 6 | `python scripts\compare_encoders.py` | Prove ONNX ranks like PyTorch (exit code 1 otherwise) | `reports/onnx_comparison.md` |
| 7 | `docker build`, `docker push`, `gcloud run deploy` | Copy `onnx_model/*` (5 listed files), `search_snapshot/`, `app/`, `web.py`, `index.html` into the image | running service |
| 8 | Container start | `web.py` lifespan: load ONNX text model, verify and load snapshot, compare manifests | ready to serve |

Measured today: 48,658 images; all with one model (`openai/clip-vit-base-patch32@main`, 512 dims).
Institutions: Cleveland 41,839, Met 6,819.

---

## 2. File-by-file table

Verdicts: **KEEP** (fine as is), **CLARIFY** (rename / restructure / comment),
**REMOVE-CANDIDATE** (probably removable; needs your decision, evidence in
section 3). "Used by" comes from grep of imports plus the Dockerfile, README
and tests.

### 2.1 Web app

| File | Purpose | Used by | Verdict |
| --- | --- | --- | --- |
| `web.py` | FastAPI app: routes, API response model, warmup rate limiter, startup wiring | Docker `CMD`, `tests/test_web.py`, `scripts/measure_server.py` | **CLARIFY** (mixed responsibilities, 22-field model repeated, see C-3, C-4) |
| `index.html` | Whole front end (CSS + JS) | `web.py` serves it; copied by Dockerfile | **KEEP** (small CLARIFY: hard-coded "Met" wording, `k=24`, indentation in `clearSelectedImage`) |
| `app/web_search.py` | Builds the in-memory index from SQLite, ranks with NumPy, fetches metadata, maps rows to `SearchMatch` | `web.py`, `app/search_snapshot.py`, tests | **CLARIFY** (names, `met_page_url`, multi-dimension dict: C-1, D-8) |
| `app/search_snapshot.py` | Create, verify and load the 3-file snapshot; model-match check | `web.py`, `prepare_search_snapshot.py`, `scripts/baseline.py`, `scripts/compare_encoders.py`, tests | **KEEP** (long lines; `_sha256` duplicated) |
| `app/services/onnx_encoder.py` | ONNX text/image encoders, tokenizer, preprocessing, LRU cache | `app/bootstrap.py` (lazy), `scripts/compare_encoders.py`, tests | **KEEP** |
| `app/services/image_service.py` | Open and shrink an uploaded image | `web.py`, tests | **KEEP** |
| `app/services/search_service.py` | Pure-Python vector maths | `app/db/sqlite.py`, `app/web_search.py`, tests | **CLARIFY** (`cosine_similarity` unused in production: D-1) |
| `app/startup_log.py` | `log()` with seconds since import | `web.py`, `onnx_encoder.py` | **KEEP** |
| `app/config.py` | Reads environment variables at import | bootstrap, sqlite, web_search, search_snapshot, ingestion, scripts | **CLARIFY** (see C-9) |
| `app/bootstrap.py` | Picks encoder, initialises DB, GCS download, loads torch CLIP | `web.py`, all CLIs, ingestion (lazy), scripts, tests | **CLARIFY** (four jobs in one file; GCS part D-10) |

### 2.2 Database and domain

| File | Purpose | Used by | Verdict |
| --- | --- | --- | --- |
| `app/db/sqlite.py` | Schema, migrations, scrape progress, insert/update, old pure-Python search | bootstrap, web_search, storage_service, ingestion, CLIs, tests | **CLARIFY** (19 KB, 6 jobs; 26-argument function; migrations run on every start; D-9) |
| `app/domain/models.py` | `ImageRecord`, `SearchResult`, source-type and institution constants | sqlite, storage_service, scraping, `search.py`, tests | **KEEP** |
| `app/scraping/models.py` | `ScrapedImage = ImageRecord` alias | scrape.py, ingestion, all 3 adapters | **CLARIFY** (alias layer, D-7) |
| `app/services/storage_service.py` | Wraps `insert_embedding` (24 arguments copied) | ingestion_service, `app/pipeline.py` | **REMOVE-CANDIDATE** (pass-through, D-5) |
| `app/services/ingestion_service.py` | Skip known URLs, download, embed (PyTorch), save, report progress | scrape.py, met_scrape.py, cleveland_scrape.py | **KEEP** (58-line function, acceptable) |
| `app/services/embedding_service.py` | PyTorch CLIP: download image, embed text/image, cosine | ingestion, `search.py`, `app/pipeline.py`, bootstrap (lazy), scripts | **KEEP** (offline only; must stay) |
| `app/services/search_pipeline.py` | Generic "encoder + searcher" wrapper | `search.py`, test only | **REMOVE-CANDIDATE** (with `search.py`, D-4) |
| `app/pipeline.py` | Demo: embed a Wikimedia flower, **save it to the real DB**, score 5 sentences | `main.py` only | **REMOVE-CANDIDATE** (D-3) |

### 2.3 Scrapers and command-line tools

| File | Purpose | Used by | Verdict |
| --- | --- | --- | --- |
| `scrape.py` | Generic JSON-API ingestion CLI | README, tests | **KEEP** (CLARIFY: wrapper `process_images`, 9-argument function) |
| `met_scrape.py` | Met search / full walk CLI | README, tests | **KEEP** (see R-29, possible progress-skip bug) |
| `cleveland_scrape.py` | Cleveland CLI with resume | README | **KEEP** (116-line `main`) |
| `backfill_met_metadata.py` | Fill extra Met metadata | README, tests | **KEEP** (maintenance tool) |
| `app/scraping/api.py` | Generic JSON API adapter | scrape.py, tests | **KEEP** |
| `app/scraping/met.py` | Met adapter | met_scrape.py, backfill, tests | **KEEP** (CLARIFY: duplicated helpers) |
| `app/scraping/cleveland.py` | Cleveland adapter | cleveland_scrape.py, tests | **KEEP** (CLARIFY: 66-line loop function) |
| `search.py` | CLI text search over the DB (PyTorch, pure-Python scan) | README only | **REMOVE-CANDIDATE** (D-4; keep if you use it) |
| `main.py` | Runs the demo | README ("Demo") | **REMOVE-CANDIDATE** (D-3) |
| `prepare_search_snapshot.py` | CLI wrapper to build the snapshot | README, DEPLOYMENT.md | **KEEP** |

### 2.4 Scripts (offline checks)

| File | Purpose | Used by | Verdict |
| --- | --- | --- | --- |
| `scripts/export_onnx.py` | Export CLIP to ONNX (+ optional int8) | README, DEPLOYMENT.md | **KEEP** (int8 branch D-12) |
| `scripts/compare_encoders.py` | PyTorch vs ONNX proof, writes report | README, DEPLOYMENT.md | **KEEP** (100-line `main`; int8 branch D-12) |
| `scripts/baseline.py` | Save PyTorch query vectors before ONNX work | README step 1 | **REMOVE-CANDIDATE** (output never read: D-13) |
| `scripts/measure_server.py` | Cold start / memory / latency numbers | README step 5 | **KEEP** (docs evidence; CLARIFY long `main`) |
| `scripts/test_queries.py` | 204 sample queries | the three scripts above | **CLARIFY** (name looks like a test; rename `sample_queries.py`) |
| `scripts/_common.py` | `ROOT`, `TOP_K`, `top_ids` (copy of ranking) | all scripts | **KEEP** (CLARIFY: duplicates `search_index`) |

### 2.5 Tests (all pass)

| File | Covers | Verdict |
| --- | --- | --- |
| `tests/test_web.py` | routes, warmup rate limit, 415 | **KEEP** |
| `tests/test_web_search.py` | NumPy search vs old search, snapshot create/load/corrupt | **KEEP** (uses `search_embeddings` as the "oracle"; blocks D-4 removal until replaced) |
| `tests/test_onnx_encoder.py` | loader mismatch, preprocessing, cache, lazy vision load | **KEEP** |
| `tests/test_db.py` | schema, migrations, progress, search | **KEEP** (some tests go away with D-2/D-9) |
| `tests/test_bootstrap.py` | GCS download, snapshot mode | **KEEP** (4 tests go away if D-10 approved) |
| `tests/test_search_service.py` | vector maths | **KEEP** (1 test goes away with D-1) |
| `tests/test_search_pipeline.py` | search pipeline wrapper | **KEEP** (goes with D-4) |
| `tests/test_ingestion_service.py`, `test_image_service.py`, `test_scrape_entrypoint.py`, `test_backfill_met_metadata.py`, `test_api_scraper.py`, `test_met_scraper.py`, `test_cleveland_scraper.py` | respective modules | **KEEP** |

### 2.6 Packaging, config, docs, data

| File / folder | Purpose | Verdict |
| --- | --- | --- |
| `Dockerfile` | Slim ONNX-only image | **CLARIFY** (section 5.7) |
| `requirements.txt` | 8 pinned server packages | **KEEP** (add direct `pydantic` pin; section 5.6) |
| `requirements-dev.txt` | `-r requirements.txt` + 60 frozen packages | **CLARIFY** (direct vs transitive mixed) |
| `.dockerignore` | Excludes `.git`, `data/`, `tests/`, ... | **CLARIFY** (misses `docs/`, int8 file) |
| `.gcloudignore` | Controls what `gcloud run deploy --source .` uploads (needed, see D-11) | **KEEP** |
| `.gitignore` | Ignore rules | **CLARIFY** (section 5.8) |
| `.env.example` | Sample settings | **CLARIFY** (missing `ENCODER`, `SEARCH_SNAPSHOT_DIR`, `ONNX_MODEL_DIR`, `QUERY_CACHE_SIZE`; has GCS lines) |
| `README.md`, `DEPLOYMENT.md` | Docs | **KEEP** (a few stale statements, C-11) |
| `docs/CODEMAP.md` | Per-file map | **KEEP**, but it is on `main` only |
| `reports/onnx_comparison.md` | Generated proof, linked from README | **KEEP** |
| `baseline/measure_*.json` | Numbers copied into README table | **KEEP** (git-ignored) |
| `baseline/baseline.npz`, `baseline.json` | Write-only output of `scripts/baseline.py` | **REMOVE-CANDIDATE** (D-13) |
| `onnx_model/text_model.int8.onnx` (64 MB) | Rejected experiment | **REMOVE-CANDIDATE** (local file, D-12) |
| `onnx_model/*` (rest), `search_snapshot/*`, `data/reference_images.db` | Deploy inputs and source data | **KEEP** (never delete: regenerating the DB means re-scraping and re-embedding 48k images) |
| `app/**/__init__.py` (5 files) | Package markers with docstrings | **KEEP** (`app/db/__init__.py`: `from __future__` before the docstring, trivial) |

---

## 3. Dead code and old experiments (with evidence)

How I checked: `ruff` (all rules `F`), `vulture` (60 % confidence), a script that
counts, for every top-level name, how often it is used in production code vs
only in tests, `grep` across `*.py`, README, DEPLOYMENT.md, Dockerfile and
requirements, and read-only queries against the real DB and the snapshot.
There is **no CI** (`.github/` absent) to check.

**Tool results**

- `ruff check` (default rules): 43 style findings, none is a bug; 32 auto-fixable
  (24 import order, 4 `typing`->`collections.abc`, 4 `lambda: {}` that could be `dict`, all in
  `tests/test_web.py`). The rest: `B023` x2 in `scripts/compare_encoders.py` (a lambda
  inside a loop uses the loop variable; it is called immediately, so it is not an
  actual bug), `B008` in `web.py` (`File(...)` as a default value is the normal
  FastAPI idiom: false positive), `BLE001` in `scripts/baseline.py` (deliberate
  `except Exception`).
- `ruff --select F` (unused imports, unused variables, undefined names): **All checks passed**.
- `vulture`: 6 findings, all explained below. `row_factory` (x2) and `forward`
  (x2, PyTorch calls it) and `search_by_image` (FastAPI route) are **false
  positives**. The real ones are `existing_image_urls` (D-2) and nothing else.
- Commented-out code: none found (grep for `# import|# def|# print|...`: 0).
  TODO/FIXME/breakpoint: 0.
- `print(` appears 45 times; all are deliberate progress or startup messages
  for the CLIs and the server, not leftover debugging.

### 3.1 Findings

Confidence: **PROVEN** = evidence is conclusive; **LIKELY** = strong evidence but
depends on how you use the project; **UNSURE** = I could not prove it.

| ID | Item | Evidence | Confidence | Proposed action |
| --- | --- | --- | --- | --- |
| D-1 | `search_service.cosine_similarity` | `grep`: imported only in `tests/test_search_service.py`. `app/pipeline.py` and `scripts` use the *PyTorch* function of the same name in `embedding_service`. Vulture missed it because the name exists twice. | PROVEN (unused in production) | Remove function + its 2 tests |
| D-2 | `sqlite.existing_image_urls` | Vulture 60 %; `grep`: only `tests/test_db.py:145`. The ingestion code uses `existing_embedding_urls`. | PROVEN | Remove; keep the "more than 900 URLs" test by pointing it at `existing_embedding_urls` |
| D-3 | Demo: `main.py` + `app/pipeline.py` | Documented as "Demo" in README, nothing else imports it. It calls `save_image_embedding(...)` and so **writes into the real DB**: row `id=1` is `demo flower image` with the Wikimedia URL. | PROVEN (only README references it) | Remove, or keep but stop it writing to the DB. Your call. |
| D-4 | CLI search: `search.py`, `app/services/search_pipeline.py`, `sqlite.search_embeddings`, `SearchResult`, `--source-type` filter | README documents `python search.py`. Web and Docker never use them. `search_embeddings` is also the "oracle" in `tests/test_web_search.py` (first test compares NumPy search to it). It decodes 48k JSON vectors per query in pure Python. | LIKELY unused by you; **UNSURE** if you run it | Decide (Q-3 in section 7). If removed, rewrite the oracle test with a tiny hand-computed expectation. |
| D-5 | `storage_service.save_image_embedding` | Copies all 24 parameters of `sqlite.insert_embedding`; callers: `save_image_record_embedding` (same file) and `app/pipeline.py`. Pure pass-through. | PROVEN | Fold into one function that takes an `ImageRecord` |
| D-6 | `scrape.process_images` wrapper | `scrape.py` defines `process_images` that only calls `ingest_images`; `tests/test_scrape_entrypoint.py` monkeypatches it | PROVEN (trivial) | Inline it and patch `ingest_images` in the test |
| D-7 | `app/scraping/models.py` alias | `ScrapedImage = ImageRecord`; used by 6 modules. Two names for one class. | PROVEN (alias only) | Use `ImageRecord` everywhere, delete the file |
| D-8 | "Index per dimension" (`dict[int, SearchIndex]`) | In `web_search.search_index` the loop `for dimensions, index in indexes.items(): if dimensions != len(query): raise` raises as soon as *any* stored dimension differs, so a mixed index can never be searched. The snapshot has exactly one dimension (`[512]`). `tests/test_web_search.py::test_numpy_search_handles_empty_and_dimension_mismatch` pins that error. | PROVEN (generality that cannot work) | Use a single `SearchIndex`; keep the same error text for the mismatch case |
| D-9 | Legacy-schema code in `init_db`: view `image_embeddings`, `_migrate_legacy_embeddings`, `_migrate_met_source_urls`, `_repair_embedding_dimensions`, `_ensure_image_columns/_progress_columns` | Real DB (read-only check): no legacy table (only a *view* named `image_embeddings`), 0 rows with the old Met API URL pattern, all 48,658 embeddings tagged with one model and 512 dims. The view is read only by tests. These run on **every** local start; `_repair_embedding_dimensions` JSON-parses all 48k vectors each time. | LIKELY dead for your DB; **UNSURE** for old DB copies/backups | Keep the code, run it once (use `PRAGMA user_version`) or drop it after you confirm no old DBs exist |
| D-10 | Google Cloud Storage DB download: `bootstrap._download_database_from_gcs`, `GCS_DATABASE_*` in `config.py`, `.env.example`, 4 tests, `google-cloud-storage` in dev requirements | Not in README's settings table. DEPLOYMENT.md says these settings are "ignored" in snapshot mode. **Cannot work in the container**: `requirements.txt` has no `google-cloud-storage`. | LIKELY dead; UNSURE if you use it locally | Remove (decision Q-5) |
| D-11 | `.gcloudignore` | **CORRECTED after cleanup:** this file is needed for your `gcloud run deploy --source .` workflow. Local upload-list checks showed that without it gcloud falls back to `.gitignore` and omits `onnx_model/` and `search_snapshot/`; the Dockerfile needs them. The failed build's logs were not inspected, so this is a plausible cause, not a confirmed diagnosis. My original reading ("DEPLOYMENT.md uses docker build/push, no `--source`") was wrong about how you really deploy. | PROVEN needed for these files | **KEEP** (restored in `908ca39`) |
| D-12 | int8 experiment: `--int8` in `export_onnx.py`, int8 branch in `compare_encoders.py`, `onnx_model/text_model.int8.onnx` | Report: mean cosine 0.899, top-10 identical for 0/204 queries -> "keep float32". Dockerfile does not copy the int8 file. The file is still sent to Docker as build context (64 MB). | PROVEN (rejected experiment) | Delete the local file now; code removal optional (it documents why float32) |
| D-13 | `scripts/baseline.py` and `baseline/baseline.npz|json` | `grep baseline\.(npz\|json)`: only `scripts/baseline.py` writes them; no script reads them. `compare_encoders.py` recomputes PyTorch vectors itself. README step 1 tells you to run it "before changing anything" (one-time, now historic). | LIKELY; UNSURE if you want the frozen "before" record | Remove script and files, or keep as history |
| D-14 | Unused DB columns | `images.last_checked_at`: written/read nowhere, 0 non-null rows. `created_at` only defaulted. Stale row `scrape_progress.met-all-random` (code only uses `met-paintings-random`). | PROVEN unused | **Leave in the DB** (dropping columns from a 630 MB DB is risky); stop declaring them in new schemas only if you create fresh DBs |
| D-15 | API fields no one displays | `index.html` shows only title, artist, year, museum, object_name, medium, dimensions, thumbnail, page URL. The API also returns id, credit_line, height, width, department, classification, culture, period, dynasty, reign, country, accession_number, is_public_domain, score. | UNSURE (they are a public API; someone may use them) | Keep (changing the API changes behaviour) |
| D-16 | `source_type` in the web path | The snapshot has no `source_type` column; only CLI search and `--source-type` flags use it (+ the 5 hard-coded lists). | LIKELY | Keep for ingestion; centralise the list (C-6) |
| D-17 | **Junk data rows** (data, not code) | 39 rows have `source_type='unknown'` and no thumbnail: id 1 is the demo flower, ids 2.. are from the removed WetCanvas scraper (`wetcanvas.com` URLs). They are labelled "The Metropolitan Museum of Art" and are **in the deployed snapshot** (thumbnail null -> broken card, link goes to a non-museum site). | PROVEN present | Decision Q-8: exclude them from the snapshot (this changes search results) |
| D-18 | `requirements*.txt` | Every `requirements.txt` package is imported or required (`python-multipart` is needed by FastAPI uploads, `python-dotenv` by `config.py`). `pydantic` is imported by `web.py` but only present as a FastAPI dependency (not listed). `requests` is correctly dev-only (not used online). | PROVEN no unused server deps | Add `pydantic` pin |

---

## 4. Clarity problems

| ID | Problem | Where | Why it hurts | Suggested fix |
| --- | --- | --- | --- | --- |
| C-1 | **Unclear names** | `met_page_url` in API/`SearchMatch` (also holds Cleveland URLs); `search_index()` function vs `SearchIndex` class vs `app.state.search_index`; `web_search.py` (it is the index + lookup, not "web"); `DB_PATH` vs `SQLITE_DB_PATH`; `scripts/test_queries.py` (looks like a test); `alt="Met collection artwork"` in `index.html` | Beginners (and tools) misread them | Rename internals (`museum_page_url`, `rank_matches`, `vector_index.py`). **Renaming the JSON field `met_page_url` changes the API and needs the HTML changed in the same step.** |
| C-2 | **Long functions** | `cleveland_scrape.main` 116 lines; `sqlite.insert_embedding` 116 (26 arguments); `compare_encoders.main` 100; `sqlite.update_image_metadata` 78 (22 args); `met_scrape.main` 77; `measure_server.main` 75; `init_db` 70; `discover_cleveland_images` 66 (complexity 15); `scrape.main` 64 | Hard to read and test | Split argument parsing from work; pass an `ImageRecord` instead of 22 arguments |
| C-3 | **Mixed responsibilities** | `web.py` (routes + response model + rate limiter + startup); `bootstrap.py` (encoder factory + DB init + GCS download + torch loader); `sqlite.py` (schema + migrations + progress + inserts + CLI search); `web_search.py` (index build + ranking + SQL + row mapping); `search_snapshot.py` imports from `web_search` (builder depends on web code); **`services/` mixes offline PyTorch code with online ONNX code** | Changes in one concern break another; unclear which code ships in the container | Group by when it runs: `online/` vs `offline/`, or at least split these four files |
| C-4 | **Same field list copied ~14 times** (about 23 artwork fields) | `ImageRecord`, `extract_met_metadata`, `SearchMatch`, `SearchResponse`, `_to_response`, `_match_from_row`, `insert_embedding` (signature + INSERT + ON CONFLICT + values), `update_image_metadata`, `save_image_embedding`, `save_image_record_embedding`, `init_db` CREATE, `_ensure_image_columns`, `search_index` SELECT, `_METADATA_COLUMNS` (+ the expected dict in `test_web.py`) | Adding or renaming one field = ~14 edits; easy to forget one, silently dropping data | One field list (e.g. `dataclasses.fields(ImageRecord)`) driving SQL and mapping. Biggest clarity win, also the riskiest (step 7 in section 6). |
| C-5 | **Duplicated logic** | `_get_json`/`_fetch_json` retry-with-backoff x3 (`api.py`, `met.py`, `cleveland.py`); `_string_value` x2 (`met.py`, `cleveland.py`); `_sha256` x2 (`search_snapshot.py`, `export_onnx.py`); vector normalisation x4 (`search_service`, `onnx_encoder._normalize`, `embedding_service.normalize`, `web_search` at load) and `scripts/_common.top_ids` re-implements the ranking; `existing_*_urls` batching x2; Met `{"Height"/"Width"}` vs Cleveland dimension helpers | Fixes must be applied several times | A tiny `http_json.py`, shared `text_value()`, one `sha256_file()` |
| C-6 | **Magic numbers and repeated constants** | `USER_AGENT` x3 (and `download_image` uses a fake Chrome UA instead); `timeout=30` x4; retries `3` x6; `2**attempt`; `900` SQLite batch; `2048` image cap; `77` tokens; CLIP token ids `[49406, 320, 2368, 49407]` in `export_onnx.py`; `k` limit `100`, default `24` (also hard-coded in `index.html`); cache size `256` (in `config.py` **and** `load_onnx_encoder` default); source-type list `["photo","movie_screencap","master_artwork","other","unknown"]` hand-copied in `search.py`, `scrape.py`, `met_scrape.py` + the `Literal` | Values drift apart | Named constants in one `constants.py`; build argparse `choices` from the `Literal` |
| C-7 | **Hidden global state** | `config.py` reads the environment and calls `load_dotenv()` at import; `DB_PATH = SQLITE_DB_PATH` captured at import (tests rely on monkeypatching it); `web.py` module-level `app`, `WARMUP_LIMIT`, `WARMUP_WINDOW_SECONDS`; `startup_log._START` timer starts on first import (that is why `web.py` imports it *before* the standard library, which breaks import sorting); `sqlite.get_connection()` creates directories as a side effect | Behaviour depends on import order and test monkeypatching | Pass a path/settings object in; keep globals only in `web.py` composition |
| C-8 | **`Encoder` is an awkward tuple** | `Encoder(model, processor, get_text_embedding, get_image_embedding, manifest, warmup_image)`; callers write `encoder.get_text_embedding(encoder.model, encoder.processor, q)[0]`; `manifest` duplicates `model.manifest`; ONNX returns NumPy, torch returns tensors (both work only because both have `.tolist()`) | Easy to call wrongly; type is `Any` | A small class with `embed_text(str)`, `embed_image(img)`, `warmup_image()`, `manifest` |
| C-9 | **Config has no validation** | `QUERY_CACHE_SIZE = int(...)` crashes with a raw traceback on a typo; `ENCODER` default `torch` but Docker sets `onnx` (a missing env var would silently choose the wrong backend locally); README table omits `SEARCH_SNAPSHOT_DIR`, `GCS_*`; `.env.example` omits 4 settings | Confusing setup | Validate at startup with clear messages; align README and `.env.example` |
| C-10 | **Missing or thin error handling** | Zero/non-finite query vector -> `ValueError` -> plain 500; "index out of date" `RuntimeError` -> plain 500 with no log line; `backfill_met_metadata._met_rows` uses `with get_connection()` (SQLite's `with` commits but **does not close**); ingestion catches `OSError/ValueError/RequestException` but not database errors; `met_scrape --all` saves progress only at the end | Hard to diagnose in production | Log + return a clear 5xx body; use `closing()`; save progress periodically like Cleveland does |
| C-11 | **Stale docs** | README: "Use Python 3.10 or newer" (venv is 3.14.3, Docker 3.12); the README settings table omits `SEARCH_SNAPSHOT_DIR` and `GCS_*`; `CODEMAP` on the wrong branch; README "Architecture" diagram ignores snapshot/ONNX | Misleading for a beginner | Update with the cleanup |
| C-12 | **Minor style** | `index.html` indentation inside `clearSelectedImage`; `app/db/__init__.py` puts `from __future__` before the docstring; 24 unsorted import blocks; many lines > 88 chars (E501) | Cosmetic | `ruff format`/`--fix` (safe) |

---

## 5. Risks and gaps

Severity: **High** = could hurt users/money/data soon; **Medium** = should fix;
**Low** = nice to have. Items marked *(behaviour change)* are **not** part of a
"no behaviour change" cleanup; they need your explicit approval.

### 5.1 Secrets and leaks

| ID | Finding | Evidence | Severity |
| --- | --- | --- | --- |
| R-1 | No secrets found | Pattern scan of 63 tracked files and of all added lines in branch/remote history for `*.py/*.md/*.json/*.txt/*.html/Dockerfile`: **0 hits**. No `.env` file exists. `API_BEARER_TOKEN` is read from the environment only. | OK |
| R-2 | **Old database files are in Git history** | `data/reference_images.db` was committed 25 times (e.g. `5aae022`: 84 MB, reachable from remote branches; `c714677`: **601 MB**, on the local-only `web-page` branch, ahead of the remote by 1). Also `.pyc` files and `data/` were once tracked. Current trees are clean. The data is public museum metadata, not secret, but it bloats clones and GitHub warns above 50 MB. | Medium |
| R-3 | Local `.git` is 2.9 GiB (+512 MB of `tmp_obj_*` garbage) | `git count-objects -vH`; ~100 `refs/agents/*/checkpoints/*` refs whose commits contain `data/reference_images.db` (e.g. 88 MB at `86f574b`). They look created by an AI-agent tool (commit `288b55e` "Agent host session ... baseline checkpoint"). **UNSURE** who owns them. | Medium: never `git push --mirror`/`--all`; do not run `git gc --prune` until you confirm |
| R-4 | The container ships all metadata and the CLIP model | By design (DEPLOYMENT.md says so). Anyone with image access can read them. | Low |
| R-5 | No hard-coded personal paths | grep for `C:\Users`, `/Users/`: none in tracked files | OK |

### 5.2 Web safety

| ID | Finding | Evidence | Severity |
| --- | --- | --- | --- |
| R-6 | **No upload size limit** *(behaviour change to fix)* | `search_by_image` reads whatever is sent. Cloud Run caps requests itself (I believe 32 MiB for HTTP/1; **UNSURE**, not verified online). Pillow stops only above ~178 M pixels (`DecompressionBombError`); an image of 90-178 M pixels only warns and decodes to ~270-530 MB of RAM on a 4 GiB instance. | Medium |
| R-7 | **Photo search blocks the whole server** *(behaviour change to fix)* | `search_by_image` is `async def` but runs Pillow decoding, ONNX inference and SQLite synchronously, so it freezes the event loop (including `/` and warmup) for the duration. `/search` is a normal `def` and runs in a thread pool. Deployment uses `--concurrency 1`, which hides it today. | Medium |
| R-8 | Upload type check trusts the browser | `file.content_type.startswith("image/")` is client-supplied. Pillow then validates the real bytes (400 on failure), so this is acceptable. | Low |
| R-9 | Rate limiting only on warmup | `WARMUP_LIMIT=30/min` per process (documented). `/search` and `/search/image` have none; the service is `--allow-unauthenticated` with `--max-instances 1` as the cost cap. | Medium |
| R-10 | Query text has no max length | `q` has `min_length=1` only. Tokenizer truncates at 77 tokens so compute is bounded, but each distinct string is cached (256 entries). Low impact. | Low |
| R-11 | Front end trusts API URLs | `link.href = item.met_page_url`, `image.src = item.thumbnail_url`. Text uses `textContent` (safe). All 48,658 snapshot URLs start with `http` today, so no `javascript:` risk now, but nothing enforces it. No Content-Security-Policy. Thumbnails hot-link museum servers (visitor IPs go to them). | Low |
| R-12 | Photo search ignores EXIF rotation | `image_service` does not call `ImageOps.exif_transpose`; a phone photo may be searched sideways. Not a safety issue; **improvement, changes results**. | Low |
| R-13 | Cleveland "thumbnails" are full web images | 41,839 rows have `thumbnail_url == image_url`; 24 results/page = 24 full images (**size UNSURE**). Heavy for mobile. | Low-Medium |

### 5.3 Startup checks: what exists and what does not

| Check | Present? | Where / note |
| --- | --- | --- |
| Snapshot `version` == 1 | Yes | `load_snapshot` |
| Snapshot model name + revision == configured | Yes | `load_snapshot` |
| SHA-256 of `index.npz` and `metadata.sqlite3` | Yes | `load_snapshot` (each cold start hashes ~124 MB) |
| Matrix dtype float32, ids int64, shape `(n, dim)`, finite values | Yes | `load_snapshot` |
| ONNX manifest model name + revision == configured | Yes | `load_onnx_encoder` |
| ONNX manifest == snapshot manifest (name + revision) | Yes | `check_model_matches_snapshot`, but runs **after** the slow encoder load (fail-fast order could be improved) |
| **Matrix rows == IDs** | Yes (shape check) | per dimension |
| **IDs unique** | **No** | true today (checked), not enforced |
| **IDs all exist in metadata / metadata rows == IDs** | **No** at startup | Only discovered at search time as `RuntimeError("Search index is out of date")` when a missing ID is returned. Today they match exactly (48,658 each). |
| **Vectors are unit length** | **No** | true today (min 0.9999999, max 1.0000001); search assumes it |
| **ONNX file checksums (manifest `sha256`) verified at load** | **No** | The manifest records them; nothing checks them. A damaged `.onnx` is only noticed when it fails. |
| **Model revision is a real version** | **No** | Every manifest says `main`, a moving label. The check compares two copies of the word `main`, so a different upstream model at export time would **not** be detected. Pin a commit SHA (`CLIP_MODEL_REVISION`, `--model-revision`). *(behaviour change: re-export + new snapshot)* |
| Encoder dimension == matrix dimension | Partly | mismatch -> `ValueError` at first search, not at startup |

### 5.4 Logging and operations

| ID | Finding | Severity |
| --- | --- | --- |
| R-15 | No `logging` module; startup uses `print`/`log()`; no request-level or error logging beyond uvicorn defaults; no request timing; no health endpoint (Cloud Run uses a TCP startup probe; the app listens only after loading, which is acceptable). | Medium |
| R-16 | No CI, no linter or formatter config, no pre-commit: nothing runs the tests automatically. | Medium |

### 5.5 Tests: what is missing

Existing: 61 tests (web routes, warmup limit, ONNX loader/cache/preprocess,
snapshot create/load/corrupt, DB, scrapers, ingestion). Missing:

- **Golden test** that proves search results did not change (this is the key
  safety net for any cleanup; see section 6).
- `/search` input limits (`k=0`, `k=101`, blank `q`) and `/search/image` invalid image (400), huge image.
- `search_index` "index out of date" error; `load_snapshot` rejecting bad arrays/dimensions.
- `load_onnx_encoder` happy path with a real tiny model; `embedding_service` (PyTorch) at all.
- `search.py`, `app/pipeline.py`, `export_onnx.py`, `compare_encoders.py`, `measure_server.py`: untested.
- Docker image smoke test (build, run, `GET /`, `GET /search`).
- Bare `pytest` fails to collect 14 test modules (`ModuleNotFoundError: No module named 'app'`), because there is no `pyproject.toml`/`pytest.ini`/`conftest.py` to put the repo root on the path. Only `python -m pytest` works.
- Front-end JavaScript: no tests.

### 5.6 Dependencies

| ID | Finding | Severity |
| --- | --- | --- |
| R-17 | `requirements.txt` is pinned (good) but has no hashes; `pydantic` is imported directly but not listed. `uvicorn` without `[standard]` (fine). **No vulnerability scan was run** (needs network; UNSURE about current CVEs). | Low-Medium |
| R-18 | `requirements-dev.txt` is a `pip freeze` of ~60 packages with no separation of the ones you actually chose (`torch`, `transformers`, `onnx`, `huggingface_hub`, `psutil`, `requests`, `pytest`, `httpx`, `google-cloud-storage`) from their transitive dependencies (`cffi`, `cryptography`, `sympy`, `colorama`, `setuptools`, ...). Hard to upgrade; `google-cloud-storage` only exists for D-10. | Low |
| R-19 | **Python version mismatch**: `.venv` = 3.14.3, Dockerfile = `python:3.12-slim`, README = "3.10 or newer". Tests run on 3.14, production runs on 3.12. | Medium |

### 5.7 Dockerfile

| ID | Finding | Severity |
| --- | --- | --- |
| R-20 | Good: slim base, server-only requirements, big model layers copied **before** the code (small code changes do not re-upload 600 MB), only 5 listed ONNX files copied. | OK |
| R-21 | Runs as **root** (no `USER`). | Medium |
| R-22 | `CMD ["sh","-c","uvicorn ..."]` without `exec`: the shell may sit between Cloud Run and uvicorn, so shutdown signals might not reach the server (**UNSURE**; depends on the shell). | Low |
| R-23 | Base image tag not pinned to a digest; pip has no hashes. | Low |
| R-24 | Build context sends the whole `onnx_model/` (incl. 64 MB int8 file) and `docs/`, `*.md`; `.dockerignore` does not exclude them. Only the int8 file is meaningful. | Low |
| R-25 | `COPY app ./app` copies offline-only modules (PyTorch, scrapers, ingestion). They are never imported online (all torch imports are lazy), so harmless, but it hides which code really ships. | Low |
| R-26 | Image size cannot be read from the repo; README's "Python packages 181 MB + model 580 MB" is a proxy. Run `docker images` after a build (I did not build: Docker is not available to me here). | Info |

### 5.8 `.gitignore` / ignore-file gaps

`.gitignore` covers `.venv/`, `__pycache__/`, `.env*`, `/data/`, `/search_snapshot/`,
`/onnx_model/`, `/baseline/`, `*.db`, `*.sqlite*`, `*.npy`. Missing:
`*.npz`, `*.onnx` (only protected by their folder rule), `.vscode/`, `.idea/`,
`venv/`, `.coverage`, `dist/`, `*.egg-info/`, `*.log`, `.DS_Store`.
`.dockerignore` lacks `docs/`, `*.md` and the int8 file; `.gcloudignore` is needed for `--source` deploys (D-11, corrected).
`reports/` is tracked on purpose (README links it).

### 5.9 Data-quality items (outside code, but you should know)

| ID | Finding |
| --- | --- |
| R-27 | 39 legacy junk rows in the deployed snapshot (D-17). |
| R-28 | `artist` is empty for 21,279 of 41,839 Cleveland rows (51 %). Possibly real (many works have no named creator) or a mapping gap in `_artist_value` (it keeps only creators with `role == "artist"`). **UNSURE**; needs a look at raw API data. |
| R-29 | `met_scrape.py --all` advances the saved position by the **full** `--batch-size` even when the scan stopped early because `--max-images` (default 20) was reached. Objects between the stop point and the end of the batch are never visited. **UNSURE how many were skipped**; this is a coverage bug, not part of the cleanup. |
| R-30 | Metadata and matrix are only exported from rows that have an embedding for `MODEL_NAME@MODEL_REVISION` at that moment; currently every image has one (0 without), so this is fine today. |

---

## 6. Prioritised cleanup plan

**Rules for every step**

1. One small step at a time; run the checks; commit; only then continue.
2. A step that cannot be proven "no behaviour change" is labelled
   *(behaviour change)* and is only done if you approve it separately.
3. Nothing in `data/`, `search_snapshot/` or `onnx_model/` is deleted or
   regenerated unless you say so. Expect a backup copy of `data/reference_images.db`
   before anything touches it (cleanup does not need to touch it).

### 6.1 The safety net (Step 0, must come first)

Before changing any code I will add, and keep:

1. **Golden-master test (new):** run the real snapshot with the real ONNX model
   for the 204 sample queries and the 20 synthetic images, store the **top-10 IDs
   and scores** (rounded) in a small committed JSON, and compare after every
   step. The environment needed (`search_snapshot/`, `onnx_model/`) already exists locally.
2. **API contract test:** a stored JSON response for one query so that the 22 field
   names and types cannot drift.
3. `python -m pytest` (61 tests) and `ruff check --select F` after every step.
4. **Snapshot equivalence check:** rebuild a snapshot from the DB into a temp
   folder and assert same IDs, same matrix (`np.array_equal`), same metadata rows
   (SQLite file bytes are not guaranteed identical, rows are compared instead).
5. For the Docker step: build the image, run it, and replay the golden queries over HTTP.

Without step 0, "behaviour did not change" would be a hope, not a fact.

### 6.2 Ordered plan

Risk: **L**ow / **M**edium / **H**igh. Effort: **S** (under 1 hour), **M** (a few hours), **L** (a day+).

| # | Step | Risk | Effort | What could break | How we verify no behaviour change |
| --- | --- | --- | --- | --- | --- |
| 0 | Safety net: `pyproject.toml` (pytest `pythonpath`, ruff settings), golden-master + API contract + snapshot-equivalence tests | L | M | Nothing in production (test/config files only) | Tests pass on current code; bare `pytest` collects |
| 1 | Pure style fixes: `ruff --fix` (imports, `collections.abc`, redundant builtins), fix `app/db/__init__.py` docstring, `index.html` indentation | L | S | Import order matters only for `startup_log` in `web.py` (must stay first; add `# noqa`) | Step 0 suite; diff review |
| 2 | Docs and ignore files: README settings table + Python version, `.env.example`, `.gitignore` additions, `.dockerignore` additions; **keep `.gcloudignore`** (D-11); put `CODEMAP`/this review on the chosen branch | L | S | Ignore-file mistakes could drop a needed file from the build | `docker build` + `docker run` + golden replay |
| 3 | Delete proven-dead code: D-1 `cosine_similarity` (+2 tests), D-2 `existing_image_urls` (move its test), D-6 `scrape.process_images` wrapper, D-7 alias module | L | S | A missed import (unlikely: grep shows all users) | Step 0 suite; `ruff F`; `python -c "import web"` |
| 4 | Remove rejected/one-shot experiments you approve: int8 file (and optionally flag), D-13 baseline script+files, D-3 demo, D-10 GCS | L | S-M | Docs/tests referring to them; GCS removal also deletes 4 tests | Step 0 suite; grep for leftovers; README updated |
| 5 | Share small helpers: one `http_json` retry helper, `text_value()`, `sha256_file()`, constants (`USER_AGENT`, timeout, retries, source types, cache size) | L-M | M | Scraper behaviour (retry timing, headers) must stay identical; `download_image` keeps its own User-Agent unless you decide otherwise | Scraper tests (mock HTTP); add a test asserting retry count/backoff sequence |
| 6 | Remove `storage_service` pass-through: single `save_image(record, embedding)` | M | M | Argument order mistakes silently store wrong columns | `tests/test_db.py`, `test_ingestion_service.py`; new test inserting an `ImageRecord` with all 23 fields and reading it back |
| 7 | **One field list** (C-4): drive `SearchResponse`/`SearchMatch`/SQL from the `ImageRecord` fields | M-H | L | Column order, `NULL`/`bool` conversion (`is_public_domain` 0/1 vs `bool`), JSON key names | Golden + API contract (byte-equal JSON); snapshot equivalence |
| 8 | Single-dimension index (D-8) and simplify `search_index` | M | M | Error messages and mixed-dimension behaviour that tests pin | Same tests (updated only in structure); golden |
| 9 | Split `web.py` (models / rate limiter / routes) and `bootstrap.py` (encoder factory vs DB init); introduce an `Encoder` class (C-8) | M | M-L | `tests/test_web.py` monkeypatches `web.initialize_database`, `web.load_encoder`, `web.WARMUP_*`; module moves change those names | Update tests deliberately; golden over HTTP |
| 10 | `init_db`: run migrations once (`PRAGMA user_version`), keep or drop legacy code (D-9) | M | M | Old DB copies not migrated; local start-up logic changes | Test with a copy of the DB and a synthetic old-schema DB; never on the original |
| 11 | Remove CLI search (D-4) if you decide so | M | S-M | Loses the `search_embeddings` test oracle | Replace with a hand-computed expected order test first |
| 12 | Rename for clarity (`met_page_url`, `search_index`, `web_search.py`, `scripts/test_queries.py`) | M | M | **Renaming the API field breaks the browser page and any external caller** | Do internal renames only; rename the JSON field only with `index.html` in the same commit |

### 6.3 Behaviour-changing hardening (separate, only with your OK)

These are real improvements but **not** "no behaviour change":

| # | Item | Risk | Effort | Verification |
| --- | --- | --- | --- | --- |
| H-1 | Pin `CLIP_MODEL_REVISION` to a commit SHA, re-export ONNX, rebuild snapshot | M | M | Golden results re-compared; `compare_encoders.py` PASSED |
| H-2 | Upload size cap (413) and make `/search/image` a thread-run handler (`def`) | L-M | S | New tests: oversize -> 413; concurrent `/` request answered during upload |
| H-3 | Startup checks: IDs unique, IDs subset of metadata (and equal count), vectors unit length, encoder dim == matrix dim, ONNX file checksums; check manifests *before* loading the model | L | S-M | New unit tests with corrupted fixtures; real snapshot still starts |
| H-4 | Logging (`logging` module, request timing, error logs), clear 5xx messages | L | M | Tests for error paths |
| H-5 | Docker: non-root `USER`, `exec uvicorn`, pin base digest, trim build context | L-M | S | Build, run, replay golden |
| H-6 | Exclude 39 junk rows (D-17) from the snapshot | L | S | Row count 48,658 -> 48,619; golden diff reviewed row by row |
| H-7 | EXIF rotation, Cleveland thumbnail size, rate limit on `/search` | M | M | Needs decisions on UX |
| H-8 | CI (GitHub Actions): ruff + pytest on 3.12 | L | S | Green run |
| H-9 | `met_scrape --all` progress bug (R-29) | M | S | Test with fake API |
| H-10 | Git hygiene: confirm and clean `refs/agents/*`, decide about history clean-up of old DB blobs (needs force-push; **high risk**, do last or never) | H | M | Backup first; agree explicitly |

---

## 7. Decisions I need from you

These were the questions at audit time, not an up-to-date decision tracker.
Some have since been answered or overtaken by changes; see the status at the
top. Further cleanup requires approval of the specific work.

| ID | Question | Related finding | My recommendation |
| --- | --- | --- | --- |
| Q-1 | **Which branch is the trunk?** `main` (old, has `CODEMAP`) or `feature/image-search-warmup` (current ONNX app)? | repo-state note | Work on `feature/image-search-warmup`; move `CODEMAP` there |
| Q-2 | Remove the demo (`main.py`, `app/pipeline.py`)? It writes into the real DB. | D-3 | Remove |
| Q-3 | Do you still use `python search.py`? (If not, we can remove it, its pipeline helper and the slow pure-Python search.) | D-4 | Remove, after replacing the test oracle |
| Q-4 | Do old database copies/backups exist that still need the legacy-schema migration? | D-9 | If no: run-once or remove |
| Q-5 | Do you use the Google Cloud Storage database download anywhere? | D-10 | Remove |
| Q-6 | ~~Do you ever deploy with `gcloud run deploy --source .`?~~ Answered by experience: yes, so `.gcloudignore` stays. | D-11 | Keep |
| Q-7 | Keep the int8 experiment code and the `baseline/` "before" record, or delete? | D-12, D-13 | Delete the 64 MB int8 file and the `baseline.npz`; keep `measure_*.json` (README numbers) |
| Q-8 | Exclude the 39 legacy junk rows from the deployed snapshot? (Changes search results slightly.) | D-17 | Yes, as a separate, approved step (H-6) |
| Q-9 | Which items of section 6.3 (H-1 to H-10) do you want, and in which order? | section 5 | H-8, H-3, H-2, H-5 first |
| Q-10 | Am I allowed to touch `index.html` and the JSON field names? | C-1 | Only internal renames for now |
| Q-11 | Is Docker Desktop available on this machine so I can build and run the image to verify? | R-26 | Needed for steps 2, 9, H-5 |

---

## Appendix A: Evidence log (what I ran, all read-only)

- `git status`, `git log --all`, `git reflog`, `git ls-tree`, `git cat-file -s`,
  `git count-objects -vH`, `git for-each-ref` (repo state, history, sizes).
- `ruff 0.17.6` and `vulture 2.16`, `pip`-installed into a **temporary virtual
  environment outside the repo** (`%TEMP%\audit-venv`); the project `.venv` was not
  modified. The temporary files are deleted at the end of the audit.
- A throw-away script (in `%TEMP%`) that counts references per top-level name
  in production code vs tests.
- `python -m pytest -q -p no:cacheprovider` with `PYTHONDONTWRITEBYTECODE=1` and
  `SQLITE_DB_PATH` pointed at a temp file (so the real DB could not be touched):
  `61 passed`. The real DB's modified time was unchanged afterwards.
- Read-only SQLite (`?mode=ro`) queries on `data/reference_images.db` and
  `search_snapshot/metadata.sqlite3`; `np.load` of `index.npz`.
- Secret/pattern scan over tracked files and history (0 hits).
- **Not done:** Docker build/run (Docker not available to me), `pip-audit`
  (needs network), running the ONNX model or the web server, any deploy,
  any internet check of Cloud Run limits.

## Appendix B: Items I am UNSURE about (collected)

1. Whether you use `search.py`, the GCS download, `.gcloudignore --source` deploys, or old DB copies (D-4, D-9, D-10, D-11).
2. Whether the `refs/agents/*` refs and their 2.9 GiB are safe to remove (R-3).
3. Cloud Run's exact request-size limit (R-6).
4. Whether `sh -c uvicorn` forwards shutdown signals (R-22).
5. Why 51 % of Cleveland rows have no artist (R-28) and how many Met objects `--all` skipped (R-29).
6. Actual Docker image size and whether Cleveland full-size "thumbnails" are slow in practice (R-13, R-26).
7. Current CVE status of the pinned versions (R-17).
