# Deployment Guide: Google Cloud Run

The container includes a precomputed NumPy matrix, its image IDs, a
metadata-only SQLite database, and the CLIP text and image encoders exported to
ONNX (run with ONNX Runtime; the image has no PyTorch or Transformers). Each
instance loads them before serving requests. Searches rank the matrix and
fetch details only for matching IDs. Neither the full database nor CLIP files
are downloaded at startup.

The ONNX files and search snapshot are git-ignored and must be supplied at
build time. You can build locally as described below, or use the manual
GitHub Actions workflow described in [Deploy from GitHub](#deploy-from-github).

## Deploy from GitHub

The manual workflow checks out the selected commit on `main`, downloads a
versioned model and snapshot bundle from Cloud Storage, builds an image,
tests text and image searches, filters, and suggestions inside that image, and
deploys it to the existing Cloud Run service. It does not rebuild or update
the full database. Running it changes the live website and may incur GitHub
Actions and Google Cloud charges.

The workflow must first be merged into GitHub's default branch before it can
be run manually. Only `main` can deploy; a push alone does not deploy.
Google Cloud Workload Identity Federation has been configured for this
repository and the deployment service account named in
`.github/workflows/deploy-cloud-run.yml`. Trust is restricted to this
repository's numeric ID, `refs/heads/main`, and the `workflow_dispatch`
event. The deployment identity can read only the deployment-asset prefix,
write to the image repository, deploy the existing Cloud Run service, and
act as its runtime service account. Do not create or commit service account
keys. A different project requires equivalent identity and permissions.

The initial uploaded version, `20261201-74351-ca693a8`, predates the artwork
filters and is incompatible with the current application. Do not deploy it.
The filter-compatible version is `20261206-artwork-filter-fix-a7541c7`. It was
generated from the local database and contains 74,351 image records.
Deploying a snapshot changes the live dataset to the one it contains.

Publish a matching ONNX model and search snapshot to a **new**, unique version
in the existing bucket. First generate them using the commands below if needed;
generating a snapshot from a newer full database changes the dataset that will
be deployed. Check that the generated files are the ones you intend to publish.
Then run from the repository root in PowerShell:

```powershell
$VERSION = "replace-with-a-unique-version"
if ($VERSION -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') {
    throw "Invalid asset version"
}
$BASE = "gs://your-semantic-search-db-1735067467/deployment-assets/$VERSION"
foreach ($file in @("text_model.onnx", "vision_model.onnx", "tokenizer.json", "preprocessor_config.json", "manifest.json")) {
    gcloud.cmd storage cp --if-generation-match=0 ".\onnx_model\$file" "$BASE/onnx_model/$file"
    if ($LASTEXITCODE -ne 0) { throw "Model upload failed; use a new version on retry." }
}
foreach ($file in @("index.npz", "metadata.sqlite3", "manifest.json")) {
    gcloud.cmd storage cp --if-generation-match=0 ".\search_snapshot\$file" "$BASE/search_snapshot/$file"
    if ($LASTEXITCODE -ne 0) { throw "Snapshot upload failed; use a new version on retry." }
}
```

The generation precondition prevents these commands from overwriting an
existing object. Do not reuse or manually modify a published version: publish
a new version for every update. An interrupted upload may leave an incomplete
version; use a new version when retrying. The workflow checks both manifests,
the model checksums, both search paths, and filter queries before deployment.

On GitHub, open **Actions > Deploy Cloud Run > Run workflow**, select `main`,
and enter the version used above. Check the run's logs for success. Google
Cloud authentication uses short-lived credentials; no database, model, or
service-account key is committed to GitHub. The workflow uses the existing
Cloud Run configuration, including its model name and revision; these must
match the published manifests.

## Prerequisites

- A Google Cloud project with billing enabled.
- Docker Desktop (to build the image locally) and the Google Cloud CLI.
- Windows PowerShell, running in the repository root. Use `gcloud.cmd` below
  to avoid PowerShell's script execution-policy restriction.
- The original full database at `data\reference_images.db` and the project's
  development dependencies installed in `.venv`
  (`pip install -r requirements-dev.txt`). The full database is not stored
  in Git; restore it from your backup or Cloud Storage if needed.

## Prepare and deploy

```powershell
gcloud.cmd auth login
gcloud.cmd projects list
$PROJECT_ID = "your-project-id"
$REGION = "us-central1"
gcloud.cmd config set project $PROJECT_ID
gcloud.cmd services enable run.googleapis.com artifactregistry.googleapis.com --project $PROJECT_ID
gcloud.cmd auth configure-docker "$REGION-docker.pkg.dev"

# Read the full database locally; generate both files from one consistent snapshot.
.\.venv\Scripts\python.exe prepare_search_snapshot.py --database .\data\reference_images.db
if ($LASTEXITCODE -ne 0) { throw "Snapshot generation failed; do not deploy." }

# Export the ONNX encoders for the same model and revision, then check them.
.\.venv\Scripts\python.exe scripts\export_onnx.py
if ($LASTEXITCODE -ne 0) { throw "ONNX export failed; do not deploy." }
.\.venv\Scripts\python.exe scripts\compare_encoders.py
if ($LASTEXITCODE -ne 0) { throw "ONNX results differ from PyTorch; do not deploy." }

# Build locally and push. Create the Artifact Registry repository first if needed.
$IMAGE = "$REGION-docker.pkg.dev/$PROJECT_ID/cloud-run-source-deploy/semantic-reference-image-search:latest"
docker build -t $IMAGE .
docker push $IMAGE

gcloud.cmd run deploy semantic-reference-image-search `
    --image $IMAGE `
    --project $PROJECT_ID `
    --region $REGION `
    --allow-unauthenticated `
    --cpu 2 `
    --memory 4Gi `
    --concurrency 1 `
    --max-instances 1 `
    --set-env-vars "ENCODER=onnx,SEARCH_SNAPSHOT_DIR=/app/search_snapshot,CLIP_MODEL_NAME=openai/clip-vit-base-patch32,CLIP_MODEL_REVISION=main"
```

Replace the project placeholder with your actual project ID. If service
activation reports `UREQ_PROJECT_BILLING_NOT_FOUND`, link an active billing
account using [Google's billing instructions](https://cloud.google.com/billing/docs/how-to/modify-project).
`--set-env-vars` replaces the service's environment variables; include any
additional ones you need.

The generated `search_snapshot` and `onnx_model` folders are git-ignored and
must exist before `docker build`. Treat the metadata in the image as
accessible to anyone with access to the image. Do not commit the generated
files.

The snapshot records the model name and revision and checksums for both
files. Startup fails if they do not match the configured model or are
missing or damaged. Startup also fails if the model recorded in the ONNX
manifest differs from the one in the snapshot manifest or from
`CLIP_MODEL_NAME` and `CLIP_MODEL_REVISION`. Use the same values for snapshot
generation, ONNX export, and runtime. `main` is a mutable model revision; pin
a specific revision for reproducible results (pass `--model-revision` to the
export script and set `CLIP_MODEL_REVISION` when generating the snapshot).
The instance loads the text and image ONNX sessions on first use instead of at
startup. The page requests text warmup when the search field receives focus and
image warmup when the image picker opens; direct searches also load the needed
session. A missing text model is detected at startup, but a damaged model may
not be detected until its first load.

If upgrading an existing deployment, the Docker image selects snapshot mode
even if old `GCS_DATABASE_BUCKET`, `GCS_DATABASE_OBJECT`, or `SQLITE_DB_PATH`
settings remain: they are ignored in that mode. The command above removes
them because it replaces the environment variables. Your old bucket and
service account are not deleted or changed.

## Test and monitor

```powershell
$SERVICE_URL = gcloud.cmd run services describe semantic-reference-image-search `
    --project $PROJECT_ID --region $REGION --format 'value(status.url)'
Write-Host "Service URL: $SERVICE_URL"
Invoke-WebRequest "$SERVICE_URL/" -UseBasicParsing
Invoke-WebRequest "$SERVICE_URL/search?q=landscape&k=5" -UseBasicParsing

gcloud.cmd run services logs read semantic-reference-image-search `
    --project $PROJECT_ID --region $REGION --limit 50
```

Image transfer, loading the matrix, and loading the tokenizer can still
affect cold starts; the container logs `[startup …s]` lines (libraries
imported, tokenizer loaded, data loaded) to show where time goes. The text
and vision session logs appear when those sessions are first loaded. Measure
the new revision rather than assuming a speedup.
The image is larger than a code-only image because it packages the ONNX model,
which can increase image storage and transfer costs.
The packaged snapshot is read-only application data; updates to your original
database do not automatically update running instances.

## Update the dataset

After adding images or changing metadata, run the snapshot-generation command
again against the updated **full** database, then repeat the deployment
command. Both the matrix and metadata must be published together; don't copy
individual files between snapshots. Ensure the new revision receives traffic.
Keep the full database and its backups for ingestion and regeneration.
If you also maintain a backup in Cloud Storage, update that separately; it is
not the source used by the running snapshot-mode service.

## Troubleshooting and costs

- A missing snapshot during build means generation failed or was skipped.
- For a startup failure, check revision logs. A checksum or model mismatch
  means you should regenerate the complete snapshot with the intended model
  settings and redeploy. Do not mix files from different generations.
- If the ONNX model is missing from the image or does not match the configured
  model, re-export it with the correct model and revision, rebuild, and push.
- Increase memory if logs indicate an out-of-memory error. The matrix and
  model consume memory per instance.
- Cloud Run, Cloud Build, Artifact Registry, source storage, and network
  transfers may incur charges. Check [Cloud Run pricing](https://cloud.google.com/run/pricing)
  and set budget alerts; alerts do not cap spending. A one-instance limit
  reduces scaling but does not guarantee free usage.
- For custom domains, follow [Google's mapping guide](https://cloud.google.com/run/docs/mapping-custom-domains).
