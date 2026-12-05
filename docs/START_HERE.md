# Start here: understanding the project

This guide is a reading path, not a list of changes to make. You do not need
to understand the whole repository at once. The goal is to follow one search
from the browser to the results, then learn where the artwork data comes from.

## What to read, in order

| Order | Read | What you will learn |
| --- | --- | --- |
| 1 | This guide | The big picture and the words used throughout the project. |
| 2 | [Code map](./CODEMAP.md), especially the two search-flow sections | Which files participate in a text search and an image search. Use the rest as a reference, not something to memorize. |
| 3 | [README](../README.md), especially Setup, Web API and Architecture | How the app is configured and used. The ingestion and ONNX sections are more useful after you understand the basics. |
| 4 | [Architecture review](./ARCHITECTURE_REVIEW.md) | A **historical audit**, not a current to-do list. Read its status note first: some findings and file names have since changed. |
| 5 | [Deployment guide](../DEPLOYMENT.md) | How the container can be built locally and deployed. It describes a different build route from `gcloud run deploy --source .`; read the note below before using either. |
| 6 | [ONNX comparison report](../reports/onnx_comparison.md) | Results from one experiment comparing two ways to run the model. You can skip the numbers on your first pass. |

Use the source files linked below as you read. Reading them does not require
running their commands.

## The big picture

The website finds artworks whose *meaning* is close to a description or an
uploaded photo. It does not search for words in artwork titles alone.

```text
OFFLINE: preparing the collection
Museum APIs -> scraper -> download artwork -> PyTorch CLIP -> full SQLite database
                                                                  |
                                                snapshot builder |
                                                                  v
                                   matrix + image IDs + metadata + manifest

ONLINE: answering a search
Browser -> web API -> CLIP query vector -> compare with matrix -> best IDs
Browser <- results  <- metadata lookup    <- SQLite snapshot   <- best IDs
```

Separately, an exporter prepares the ONNX model files for the web app. The
container needs both the model files and the snapshot. An ordinary search
does not query the museum APIs or calculate embeddings for the whole
collection again.

### Words to know

| Word | Plain-language meaning |
| --- | --- |
| CLIP | The model that converts text and images into comparable numbers. |
| Encoder | The part of the model that does that conversion. There are text and image encoders. |
| Embedding or vector | A list of numbers representing a query or artwork. The current model produces 512 numbers per item. These numbers are not a title or a description. |
| Matrix | A table of artwork vectors; each row corresponds to an image ID. |
| Normalization | Adjusting a vector's length to 1. This lets the dot product used here represent cosine similarity. |
| Similarity score | A measure of how closely two vectors point in the same direction. A higher score ranks earlier; it is **not** a probability or a percentage of correctness. |
| Metadata | Descriptive information such as title, artist, museum and image URL. |
| SQLite | A database stored in a file, rather than a separate database server. |
| Snapshot | A prepared set of three files: `index.npz` (vectors and IDs), `metadata.sqlite3` (metadata) and `manifest.json` (model information and checksums). |
| ONNX Runtime / PyTorch | Two ways to run the model. The container uses ONNX; collection and comparison use PyTorch. The local web app defaults to PyTorch unless configured otherwise. |
| API / endpoint | A way for programs to communicate. An endpoint such as `GET /search` is a specific request the web app accepts. |
| Container / Cloud Run | A container packages the app and its required files; Cloud Run runs that container online. |

## Follow a text search

Imagine typing **a stormy sea** and pressing Search:

1. In [app.js](../frontend/app.js), find the `fetch` call for `/search`. The
   page sends the words and requests up to 100 matches.
2. In [routes.py](../backend/api/routes.py), find the `search` function. It rejects blank
   text, asks the selected encoder for a vector, and calls `search_index`.
3. In [onnx_encoder.py](../backend/encoders/onnx_encoder.py), find
   `get_text_embedding`. In ONNX mode it converts the text to tokens, runs
   the text model and normalizes the result. It can reuse a cached vector
   when the same text is searched again. In local default mode the PyTorch
   encoder in [torch_encoder.py](../backend/encoders/torch_encoder.py)
   does the encoding instead.
4. In [index.py](../backend/search/index.py), find `search_index`. It
   normalizes the query, compares it with the matrix, orders the scores, and
   looks up metadata for the best IDs in SQLite.
5. Back in [routes.py](../backend/api/routes.py), the matches become a JSON response.
   `showResults` in [app.js](../frontend/app.js) turns that response into
   cards.

Try explaining the path in one sentence: **words -> query vector -> scores
against artwork vectors -> best IDs -> metadata -> cards**.

## Follow a photo search

1. The image-picker code in [app.js](../frontend/app.js) sends an optional
   warmup request. In ONNX mode, this can load the image model while the user
   chooses a file.
2. The page sends the selected file to `POST /search/image`.
   [routes.py](../backend/api/routes.py) checks its declared content type and calls
   [image_service.py](../backend/search/image_service.py) to open and resize it.
3. The selected encoder creates a vector for the image. In ONNX mode,
   [onnx_encoder.py](../backend/encoders/onnx_encoder.py) prepares the pixels and
   loads the image model on first use if warmup has not already done so.
4. The same `search_index` ranking and metadata lookup used for text returns
   the matches.

Warmup is a speed optimization, not a required step. It can fail or reach a
different server instance; the search itself can still try to load the model.
The photo is sent to whichever server you are using, so use an image you are
comfortable uploading.

## Where the artwork data comes from

These are **preparation steps**, not steps that happen for each visitor:

1. [scripts/met_scrape.py](../scripts/met_scrape.py),
   [scripts/cleveland_scrape.py](../scripts/cleveland_scrape.py), and
   [scripts/whitney_scrape.py](../scripts/whitney_scrape.py) use their respective museum
   API adapters under [backend/ingestion](../backend/ingestion). A generic API entry
   point also exists in [scripts/scrape.py](../scripts/scrape.py), with
   [scrape.py](../scrape.py) preserving the original command.
2. [ingestion_service.py](../backend/ingestion/ingestion_service.py) skips known
   URLs, downloads new images and uses PyTorch CLIP to create vectors.
   [sqlite.py](../backend/storage/sqlite.py) stores records and embeddings in the full
   database, normally `data/reference_images.db`.
3. [prepare_search_snapshot.py](../prepare_search_snapshot.py) calls
   [search_snapshot.py](../backend/search/search_snapshot.py) to prepare the files
   used by the deployed search. The index selects embeddings for the
   configured model and revision; metadata is copied from the images table.
4. [export_onnx.py](../scripts/export_onnx.py) separately creates the ONNX
   text and image model files. The model name and revision must agree with the
   snapshot and runtime configuration.
5. [Dockerfile](../Dockerfile) copies those prepared inputs into the
   container. Updating the full database later does **not** automatically
   update an existing snapshot or running deployment.

Keep the full database, snapshot and model files safe. Ingestion and backfill
can change the database; snapshot generation and model export write files.
Do not run them just to learn how the code works.

### Startup: two different data paths

Look at `lifespan` in [web.py](../web.py), then
[bootstrap.py](../backend/bootstrap.py) and [config.py](../backend/config.py).
Before accepting searches, the app selects an encoder and loads an index:

- With `SEARCH_SNAPSHOT_DIR` set, it checks and loads the prepared snapshot
  and uses its metadata database. The Dockerfile sets this mode.
- Without it, it initializes the full local database and builds the in-memory
  index from that database. Initialization can create or migrate database
  structures; it is not a read-only operation.

The snapshot loader checks file checksums and array shapes, and checks model
name and revision labels. It does **not** enforce every possible consistency
check at startup. In particular, `main` is a moving revision label, not a
fixed model version; matching labels alone cannot prove identical model
contents.

## What is a golden search?

Think of it as a **saved example answer**. The project runs a set of searches,
stores their results in [search_golden.json](../tests/golden/search_golden.json),
and can later compare new results with those saved answers. A difference is a
warning to investigate, not automatic proof that the new answer is wrong.

[golden_search.py](../tests/golden_search.py) uses the real local ONNX model
and snapshot through the web app's test client. It checks status codes,
ordered IDs and approximately equal scores for example searches, plus some
edge cases and one sample response. The images are generated test images,
not museum photographs. The saved answers depend on the particular snapshot
and model; changing either can legitimately change results. This check is
useful but does not prove that every possible search or all app behavior is
unchanged.

[test_golden_search.py](../tests/test_golden_search.py) runs the comparison
as part of pytest. It skips if the local text model or snapshot index is
missing; other missing or incompatible required files can still cause it to
fail. To check explicitly from the repository root, using the existing
virtual environment:

```powershell
.\.venv\Scripts\python.exe tests\golden_search.py --check
```

This can take time and needs the prepared local artifacts. Do **not** use
`--record` casually: it overwrites the saved answers and could hide an
unintended change.

The [ONNX comparison](../reports/onnx_comparison.md) asks a different
question: do PyTorch and ONNX produce similar vectors and rankings for the
sample inputs? Its recorded float32 results matched on those samples; this
is not a guarantee for every input. Running
[compare_encoders.py](../scripts/compare_encoders.py) writes a report by
default, so reading the existing report is safer for now.

## Explore without changing the project

1. Read the text-search route above alongside the source. Find where `k`
   goes from the browser to `search_index`.
2. If the app is already running locally, search for a phrase and inspect the
   `/search` request in your browser's developer tools under **Network**.
   Compare the returned JSON with the cards. This sends a real request and
   may load models or contact image-hosting sites; it is not a deployment.
3. Follow one result ID from the ranking code to the metadata lookup. Notice
   that the API field `met_page_url` can also contain a Cleveland page URL:
   its name is narrower than its current use.
4. Read [test_web.py](../tests/test_web.py) for route examples and
   [test_search_invariants.py](../tests/test_search_invariants.py) for
   properties such as vector length and result count. Many tests use small
   temporary data or substitute encoders rather than the real collection.

To run tests later, see the project environment setup in the README. Tests
can create temporary files and caches, and the golden test can take longer
when local artifacts are present. A passing test suite is useful evidence,
not a guarantee that every real search or deployment works.

## Deployment and safety notes

- The deployment guide builds a Docker image locally. The alternative command
  `gcloud run deploy --source .` uploads source files and builds in Cloud
  Build. For that route, [.gcloudignore](../.gcloudignore) controls the
  upload and must not hide the required model and snapshot files.
- A previous source build failed. Missing uploaded files are a plausible
  cause, but the build log has not been inspected, so the exact cause is
  **UNSURE**. Check the actual build error before deciding on a fix.
- Deploying or running cloud commands can incur costs. Do not run deployment,
  export, ingestion or snapshot commands merely to read this guide.
- The [architecture review](./ARCHITECTURE_REVIEW.md) contains suggestions,
  not permission to delete or change anything. In earlier cleanup, the GCS
  database-download feature was removed without clear approval; whether it
  should be restored remains a decision for you.
