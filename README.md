# Reference Image Searcher

This project collects image links from JSON APIs, creates CLIP embeddings, and
supports semantic search over the stored images.

## Setup

Use Python 3.10 or newer. From a fresh clone, create a virtual environment,
install the pinned dependencies, and create a local environment file:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Start the web app with:

```powershell
uvicorn web:app --reload
```

Open `http://127.0.0.1:8000/`. By default the web app encodes queries with
PyTorch and downloads the CLIP model on first startup. To use the ONNX encoder
that Cloud Run uses, export it once and set `ENCODER=onnx` (see
[ONNX query encoder](#onnx-query-encoder)).
SQLite is included with Python; no database server or Docker is required. The
database is created at `data/reference_images.db`. Runtime settings are read
from `.env` or the process environment:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SQLITE_DB_PATH` | `data/reference_images.db` | Source SQLite database |
| `CLIP_MODEL_NAME` | `openai/clip-vit-base-patch32` | Hugging Face model |
| `CLIP_MODEL_REVISION` | `main` | Model revision |
| `ENCODER` | `torch` | `onnx` (ONNX Runtime, no PyTorch) or `torch`; the Docker image sets `onnx` |
| `ONNX_MODEL_DIR` | `onnx_model` | Folder written by `scripts/export_onnx.py` |
| `QUERY_CACHE_SIZE` | `256` | Number of repeated text queries cached by the ONNX encoder |
| `SEARCH_SNAPSHOT_DIR` | unset | Folder with the prebuilt `index.npz`, `metadata.sqlite3` and `manifest.json` (see [Database for deployment](#database-for-deployment)). When set, the web app uses it instead of `SQLITE_DB_PATH`; the Docker image sets it. |

## Tests

The viewer tests use Playwright's Chromium browser. After installing the
development dependencies, install the browser once and run the tests:

```powershell
python -m playwright install chromium
python -m pytest
```

The viewer tests mock search responses and image requests; they do not require
a database, model download, or access to museum servers.

## ONNX query encoder

The web server can run the CLIP text tower, and the image tower used for photo
search, with ONNX Runtime instead of PyTorch. The model is the same
(`CLIP_MODEL_NAME` at `CLIP_MODEL_REVISION`), so the stored vectors stay valid.
Startup fails if the ONNX model, the search snapshot, and the configuration
name different models. Both towers load on first use: the page starts the
text tower when the search field receives focus, and starts the image tower
when the image picker opens. A search also loads its tower if needed.

```powershell
# 1. Record what the current PyTorch encoder returns (before changing anything)
python scripts\baseline.py
# 2. Export the ONNX files to onnx_model\ (add --int8 to also try int8)
python scripts\export_onnx.py
# 3. Compare PyTorch and ONNX; writes reports\onnx_comparison.md
python scripts\compare_encoders.py
# 4. Run the server with the ONNX encoder
$env:ENCODER = "onnx"; uvicorn web:app
# 5. Measure cold start, peak memory and search latency
python scripts\measure_server.py --label mine --env ENCODER=onnx
```

The comparison in [reports/onnx_comparison.md](./reports/onnx_comparison.md)
found identical top-10 results for all 204 test queries and 20 test images.
int8 quantization changed results too much (mean cosine 0.90), so float32 is used.

### Before and after

Measured before lazy text loading on the development Windows machine, running `uvicorn web:app` with
1 worker. The size rows are the Python packages and model files; they are a
proxy, not the Docker image size (run `docker images` after building for that).

| | PyTorch (`ENCODER=torch`) | ONNX (`ENCODER=onnx`) |
| --- | --- | --- |
| Cold start (process start to first response) | 7.98 s | 3.26 s |
| Peak memory (RSS) | 625 MB | 450 MB |
| Warm text search, median / p95 | 37.1 / 60.8 ms | 31.5 / 45.7 ms |
| Python packages | 966 MB | 181 MB |
| Model files | 581 MB | 580 MB |

## API ingestion

The ingestion command expects an API returning either a JSON list of records or
an object containing a list at `--records-path`. Map the API's fields explicitly:

```powershell
python scrape.py "https://api.example.com/images" `
    --records-path data.results `
    --image-field image.url `
    --title-field title `
    --source-type photo `
    --max-images 100
```

Supported source types are `photo`, `movie_screencap`, `master_artwork`,
`other`, and `unknown`. If the API requires a bearer token, set
`API_BEARER_TOKEN` in the environment rather than putting the secret in the
command line.

The API adapter supports bounded cursor-style pagination when the response
contains a next-page URL:

```powershell
python scrape.py "https://api.example.com/images" `
    --records-path data.results `
    --next-url-field data.next `
    --max-pages 10
```

Requests are retried with exponential backoff. Provider-specific pagination
or authentication can still be added as a separate adapter when an API does
not expose next URLs.

## Met Museum ingestion

The Met uses two API calls: a collection search returns object IDs, and an
object-detail request provides the artwork image URL. Use the dedicated Met
entry point:

```powershell
python met_scrape.py "impressionism" --max-images 20
python met_scrape.py "landscape" --max-images 50 --delay 0.2
```

Met results are labeled `master_artwork` by default. Artworks without a
`primaryImage` are skipped. The Met API does not require an API key; the
adapter uses the documented paginated `v1.1/search` endpoint and stays well
below the documented request-rate limit.

To walk the complete Met object listing in a persisted random order rather than
relying on a semantic/text query, use:

```powershell
python met_scrape.py --all --batch-size 1000 --delay 0.2
```

The object listing includes works without images, so those are skipped. The
database stores both the next random-order index and its random seed in
`scrape_progress`, so the next run automatically continues with the next
random batch. The database also deduplicates image URLs. If a run is
interrupted before completion, rerunning it is safe; already stored images are
skipped.
In `--all` mode, an object is accepted only when its API `objectName` field is
exactly `Painting` (case-insensitive); object IDs themselves do not identify
the object type.

To backfill Met thumbnails and metadata for records already in the database
without recomputing embeddings, run:

```powershell
python backfill_met_metadata.py --delay 0.2
```

Use `--max-images 20` to process a bounded batch first. The command fetches
each existing Met object JSON record, stores its `primaryImageSmall` and
public `objectURL`, plus artwork metadata such as artist, object type, medium,
dimensions, department, classification, culture, period, and accession number.
It leaves the stored embeddings unchanged.

### Thumbnail dimensions

The gallery uses thumbnail pixel dimensions to reserve space before loading.
When the thumbnail is the image already downloaded during ingestion, its
dimensions are saved automatically. To fill in missing dimensions, first
back up the full SQLite database, then run a bounded batch:

```powershell
python -m scripts.backfill_thumbnail_dimensions --max-images 100 --delay 1
```

The command downloads thumbnails from their source hosts; respect their usage
policies. Use the printed last ID with `--after-id` to continue, and rerun
without `--after-id` to retry failures. It does not update a deployed snapshot:
regenerate and redeploy the snapshot after backfilling. Old snapshots continue
to work without dimensions.

## Cleveland Museum of Art ingestion

The Cleveland adapter uses the museum's Open Access API and stores its web
image URLs, artwork metadata, source page URLs, and CLIP embeddings through the
same ingestion pipeline as the other adapters.

Verify a small sample without downloading images or changing the database:

```powershell
python cleveland_scrape.py --max-images 5 --dry-run
python cleveland_scrape.py --query landscape --max-images 5 --dry-run
```

The dry run prints each discovered title, image URL, and museum page URL. Check
that these records and URLs are correct before running the real small import:

```powershell
python cleveland_scrape.py --query landscape --max-images 5 --delay 1
```

To process the complete image-bearing CMA listing, use paginated requests:

```powershell
python cleveland_scrape.py --all --batch-size 1000 --delay 1
```

To resume an interrupted `--all` run:

```powershell
python cleveland_scrape.py --all --resume --batch-size 1000 --delay 0.1
```

The persisted offset is updated while ingestion runs. To recover from a known
terminal image number manually, use `--start-index` with the API offset:

```powershell
python cleveland_scrape.py --all --start-index 17461 --batch-size 1000 --delay 0.1
```

The API is paginated in batches of at most 1000 records. Existing image URLs
are deduplicated by the ingestion service, so rerunning the command is safe.

## Whitney Museum of American Art ingestion

The Whitney adapter uses the museum's documented API endpoint
`https://whitney.org/api/artworks` and stores artwork image URLs, metadata,
source page URLs, and CLIP embeddings through the same ingestion pipeline as
the other adapters.

Verify a small sample without downloading images or changing the database:

```powershell
python whitney_scrape.py --max-images 5 --dry-run
```

Then run a small import:

```powershell
python whitney_scrape.py --max-images 20 --delay 1
```

To walk the complete Whitney listing:

```powershell
python whitney_scrape.py --all --delay 1
```

To resume an interrupted full run from persisted page progress:

```powershell
python whitney_scrape.py --all --resume --delay 1
```

Use `--max-pages` to bound a run while testing or to process the full catalog
in chunks. Existing image URLs are deduplicated by the ingestion service, so
rerunning the command is safe.

## Search

Search runs through the web app (see [Web API](#web-api)). Source types are
assigned during ingestion and are never inferred from CLIP.

Artwork medium descriptions are preserved as supplied by the source. When the
full database is initialized, it creates and backfills `image_medium_categories`
using deterministic rules for the supported categories; new or updated records
are classified the same way. An artwork can have multiple categories. Described
but unrecognized media are labeled Other, while insufficient metadata is
labeled Unknown. Classification is approximate and can be reviewed using the
original metadata. Initializing a full database without this table changes that
database, so back it up before running the migration. Existing databases and
snapshots with an older category list must be explicitly rebuilt; initialization
will report the mismatch rather than silently changing their classifications.

To make a backup and rebuild categories in a **new copy** of a full database,
stop ingestion and other database writers first, then choose new, unused paths:

```powershell
.\.venv\Scripts\python.exe rebuild_medium_categories.py --source .\data\reference_images.db --backup .\data\reference_images-backup.db --output .\data\reference_images-rebuilt.db
```

The source is opened read-only and is not replaced. The SQLite backup captures
committed data consistently, including any WAL data; the rebuilt copy retains
the other database contents. Both output paths must be unused. If rebuilding
fails, the backup remains and the incomplete rebuilt copy is removed. Review
and preserve the backup and rebuilt copy before separately deciding whether to
switch the application to the new database. Rebuild and deploy a matching
search snapshot separately.

The web/API medium filter matches these categories rather than the original
descriptions. Published snapshots must be regenerated from a migrated full
database to include the category table.

## Database for deployment

The original SQLite database is configured by `SQLITE_DB_PATH` and excluded
from Git. For deployment, generate a matching normalized matrix and
metadata-only SQLite file from the same database snapshot:

```powershell
.\.venv\Scripts\python.exe prepare_search_snapshot.py --database .\data\reference_images.db
```

The generated `search_snapshot` directory is excluded from Git but included
in the Docker image you build locally. Cloud Run loads these
files instead of downloading or processing the full database. The source
database remains necessary for ingestion and future snapshot generation.
Initialize the full database with the current application before generating a
snapshot so its metadata migrations and backfills are applied. Rebuild the
snapshot and redeploy after changing metadata, filters, or embeddings; deploying
new filter code with an older snapshot can cause filtered searches to fail.

## Deploying to Google Cloud Run

The application is containerized with a Dockerfile and ready to deploy to Google Cloud Run for a public HTTPS URL. 

**Quick start:**
1. Set up Google Cloud Project and CLI (`gcloud auth login`, etc.)
2. Generate the search snapshot from your local full database
3. Run `gcloud run deploy` with the appropriate environment variables

For step-by-step instructions with explanations, see [DEPLOYMENT.md](./DEPLOYMENT.md).
The guide also describes the manual GitHub Actions deployment: it builds from
`main` and downloads the matching model and snapshot from Cloud Storage.

**After deployment:**
- Your app will have a public HTTPS URL like `https://semantic-reference-image-search-xyz.run.app`
- Optionally map a custom domain (`semantic-search.yoursite.com`)
- New instances load the packaged snapshot and CLIP model before serving requests;
  the ONNX model files are packaged into the image at build time, not downloaded at startup
- Costs depend on usage and free-tier eligibility


## Web API

Start the FastAPI application with Uvicorn:

```powershell
uvicorn web:app --reload
```

Open `http://127.0.0.1:8000/` for the plain JavaScript search page. It
provides example queries and a responsive image grid. Select a thumbnail to
open the stored image and available artwork details in a dialog, with a link
to the source page. Use the zoom controls to enlarge or reduce the image and
scroll the image area when zoomed in; reset returns it to its fitted size.
Close it with the Close button, Escape, or a click outside
the dialog. The dialog requests the full-resolution image through
`/api/image-proxy`, which fetches it from the museum's image server so the
browser can read its pixels; this is what makes colour analysis of museum
images possible. The dialog also has an Adjustments panel: the exposure slider
filters the image in the browser, and Reset returns every filter to neutral.
The panel is disabled when only the direct museum image or thumbnail can be
loaded, because those images cannot be read by WebGL. If the proxy cannot
fetch the image, the dialog loads the stored image URL directly. If that also
fails, the dialog tries the thumbnail and labels it as such.
The dialog and its controls are implemented in `frontend/artwork-viewer.js`;
the adjustment framework lives in `frontend/analysis/`.

The model and a normalized NumPy snapshot of stored embeddings are loaded once
during application startup. Search requests encode the query, rank the
in-memory vectors, and retrieve metadata for the best matches from SQLite:

```text
GET http://127.0.0.1:8000/search?q=a+red+flower&k=24
```

Search accepts optional `source_category`, `source_institution`, `date_from`,
`date_to`, `medium`, and `object_type` query parameters. `source_institution`
accepts repeated exact source names and matches any selected source; missing or
blank source names are grouped under `Unknown`. Combine different filters to
restrict results further. Date bounds are inclusive and match artworks
whose normalized date interval overlaps the requested interval; records with
unrecognized dates are excluded when a date filter is used. Medium and object
type filters accept repeated query parameters to match any selected value within
that field. Medium values must be predefined category names; capitalization
and repeated whitespace are ignored. Object type values match the complete
normalized database value. Existing API clients passing full medium descriptions
must switch to category names. The viewer offers medium, reference source, and
year filters for text and image searches.
All available medium and reference source values are checked by default, which
leaves results unrestricted, including images without a known medium or source.
Unchecking some limits searches to the remaining checked values; unchecking all
yields no results. The checkbox on each filter button selects or clears all
its options. `Unknown` groups images whose source name is unavailable.
The year filter accepts either or both inclusive bounds, and the two fields
combine with AND. The random gallery is not filtered. All filters are also
available through the API. For example:

```text
GET http://127.0.0.1:8000/search?q=a+red+flower&source_category=museum&date_from=1900&date_to=1925&medium=Drawing&medium=Oil+colors&object_type=painting&object_type=sculpture
```

The same filters are available on `/search/image`.
Available options are returned by `/api/filter-options?field=medium`, or with
`field=object_type` or `field=source_institution`.
The frontend filter foundation in `frontend/filters.js` provides reusable
multiple-choice and year-range fields; `frontend/choice-filter-ui.js` provides
the reusable checkbox interface for multiple-choice fields.
Each result includes the stored artwork metadata and its cosine-similarity
score. `image_url` is the stored image URL, `thumbnail_url` is the thumbnail
(or the image URL when no separate thumbnail is stored), and `met_page_url`
is the source page URL, including for non-Met artworks. Image resolution depends
on the source.
For local runs without `SEARCH_SNAPSHOT_DIR`, restart the application after
ingestion so it rebuilds its in-memory index. When `SEARCH_SNAPSHOT_DIR` is
set, it loads the precomputed matrix and metadata from that directory instead;
regenerate and redeploy both files together after data changes.

The web API also supports searching with an uploaded image:

```text
POST http://127.0.0.1:8000/search/image?k=24
Content-Type: multipart/form-data
file=<image>
```

The web page provides a `Search by image` control that sends local image files
to this endpoint. Uploaded images are resized to a maximum dimension of 2048
pixels before embedding and must be valid image files.

Artwork images are served from museums that do not send CORS headers, so the
browser can display them but cannot read their pixels. The page therefore
loads artwork images through the image proxy:

```text
GET http://127.0.0.1:8000/api/image-proxy?url=https://images.metmuseum.org/...
```

The proxy only fetches images from the museum image hosts listed in
`backend/domain/image_hosts.py`, and follows redirects only to those hosts. Add
a museum's image host there when adding its scraper. It rejects non-image
responses and images larger than 60 MB, and successful responses are cached by
the browser for one day.
For either search type, the page displays the first 50 results and offers a
View more button to show up to 50 additional results when available. It
requests up to 100 results once; clicking the button does not repeat the search.
On opening the page, a random gallery is displayed. The Random gallery button
loads another selection, excluding random images already displayed during the
current page visit. After all available images have been shown, a message is
displayed; reloading the page starts a new visit.
Thumbnails keep their natural proportions in responsive columns. At a fixed
viewport size, images and appended results keep existing cards in place. If
dimensions are unknown, the page waits for thumbnail loading before displaying
the batch; failed or timed-out thumbnails show a placeholder. Resizing across
column breakpoints rearranges the gallery. If a thumbnail loads after its
placeholder appears, it keeps the placeholder's proportions to avoid movement.

When the search field receives focus, the page sends one `POST /api/warmup-text`
request per page view, allowing the text encoder to load while the user types.
Similarly, opening the image picker sends one `POST /api/warmup-image` request.
These requests do not block typing or the picker. Successful warmup returns
204; load failures return an error, and normal search can still try to load
the encoder. Each endpoint permits 30 requests per minute per server process;
excess requests return 429 with `Retry-After`. Each in-memory limit is shared
by all visitors on an instance and is not a distributed rate limit. With Cloud
Run concurrency set to 1, warmup can occupy the only request slot, delaying a
search or another visitor until it finishes. If traffic reaches another
instance, that instance must load its own model.

## Architecture

```text
API adapter -> ImageRecord -> ingestion service -> CLIP embedding
                                      |                  |
                                      v                  v
                              duplicate URL check   SQLite repository
```

SQLite separates image metadata from embeddings. Embeddings are tagged with
the model name and revision, so changing models does not silently mix
incompatible vectors. Existing databases using the old `image_embeddings`
table are migrated on initialization.
Image metadata includes `source_institution` separately from `source_type`.
`source_type` describes the image (for example, `master_artwork`), while
`source_category` describes the source website (`museum`, `reference_website`,
`movie_screencaps_website`, `other`, or `unknown`). Museum adapters assign
`museum`; generic API scrapes can set `--source-category`. Existing rows with a
known `source_institution` are migrated as `museum`. Generic API records use
`Unknown` as the institution unless a scraper supplies one; the Met adapter
explicitly assigns `The Metropolitan Museum of Art`. Future
metadata can be added with a schema migration and backfilled by requesting each row's
`source_page_url`; embeddings do not need to be regenerated. The original `date`
text is preserved, with parseable years normalized to inclusive
`date_start_year` and `date_end_year` bounds for filtering. Circa dates use their
nominal year; century shorthand such as `1800s` maps to 1800-1899, decade
shorthand such as `1960s` maps to 1960-1969, and unrecognized dates remain unset.

The project intentionally does not include generic HTML scraping or the
WetCanvas-specific scraper. Sources should be added only through APIs with
clear, documented response and usage policies. SQLite is appropriate for a
small prototype; move vector search to pgvector or a vector database when
the dataset no longer fits comfortably in an in-process Python scan.
