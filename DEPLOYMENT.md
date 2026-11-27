# Deployment Guide: Google Cloud Run

The container includes a precomputed NumPy matrix, its image IDs, and a
metadata-only SQLite database, and the CLIP text and vision encoders exported
to ONNX (run with ONNX Runtime, without PyTorch). Each
instance loads them before serving requests. Searches rank the matrix and
fetch details only for matching IDs. Neither the full database nor CLIP files
are downloaded at startup.

## Prerequisites

- A Google Cloud project with billing enabled, and the Google Cloud CLI.
- Windows PowerShell, running in the repository root. Use `gcloud.cmd` below
  to avoid PowerShell's script execution-policy restriction.
- The original full database at `data\reference_images.db` and the project's
  Python dependencies installed in `.venv`. The full database is not stored
  in Git; restore it from your backup or Cloud Storage if needed.

## Prepare and deploy

```powershell
gcloud.cmd auth login
gcloud.cmd projects list
$PROJECT_ID = "your-project-id"
$REGION = "us-central1"
gcloud.cmd config set project $PROJECT_ID
gcloud.cmd services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project $PROJECT_ID

# Read the full database locally; generate both files from one consistent snapshot.
.\.venv\Scripts\python.exe prepare_search_snapshot.py --database .\data\reference_images.db
if ($LASTEXITCODE -ne 0) { throw "Snapshot generation failed; do not deploy." }

# The snapshot is uploaded as build source, but remains excluded from Git.
gcloud.cmd run deploy semantic-reference-image-search `
    --source . `
    --project $PROJECT_ID `
    --region $REGION `
    --allow-unauthenticated `
    --cpu 2 `
    --memory 4Gi `
    --concurrency 1 `
    --max-instances 1 `
    --set-env-vars "SEARCH_SNAPSHOT_DIR=/app/search_snapshot,CLIP_MODEL_NAME=openai/clip-vit-base-patch32,CLIP_MODEL_REVISION=main"
```

Replace the project placeholder with your actual project ID. If service
activation reports `UREQ_PROJECT_BILLING_NOT_FOUND`, link an active billing
account using [Google's billing instructions](https://cloud.google.com/billing/docs/how-to/modify-project).
When prompted to create the `cloud-run-source-deploy` Artifact Registry
repository, confirm if appropriate. `--set-env-vars` replaces the service's
environment variables; include any additional ones you need.

The `.gcloudignore` deliberately includes `search_snapshot`, while excluding
the full database and secrets. Docker requires this directory to exist before
building. Cloud Build uploads the snapshot to its source storage and includes
it in the image; treat the metadata as accessible to anyone with access to
the build source or image. Do not commit the generated files.

The snapshot records the model name and revision and checksums for both
files. Startup fails if they do not match the configured model or are
missing or damaged. The Docker build is multi-stage: a build stage installs
PyTorch, downloads the CLIP model, exports its text and vision encoders to
ONNX with `export_onnx_model.py`, and fails the build if the ONNX embeddings
differ from PyTorch's. The runtime image installs only `requirements-web.txt`
(no PyTorch or Transformers) and copies the exported `onnx_model` directory.
Startup fails if its recorded model name and revision do not match
`CLIP_MODEL_NAME` and `CLIP_MODEL_REVISION`. The vision encoder loads on the
first image search to shorten cold starts.
Use the same `CLIP_MODEL_NAME` and `CLIP_MODEL_REVISION` for snapshot
generation, image build, and runtime. `main` is a mutable model revision;
pin a specific revision for reproducible results.

The source deployment command above builds the default model and revision.
For a different model or pinned revision, build an image with Docker build
arguments `CLIP_MODEL_NAME` and `CLIP_MODEL_REVISION`, push that image, and
deploy it with matching runtime environment variables and a matching
snapshot. Merely changing the runtime variables cannot package new files.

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

Image transfer, loading the matrix, and loading CLIP can still
affect cold starts. Measure the new revision rather than assuming a speedup.
Packaging CLIP increases build time and image size and can increase image
storage and transfer costs.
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
  model, rebuild with the correct model and revision.
- Increase memory if logs indicate an out-of-memory error. The matrix and
  model consume memory per instance.
- Cloud Run, Cloud Build, Artifact Registry, source storage, and network
  transfers may incur charges. Check [Cloud Run pricing](https://cloud.google.com/run/pricing)
  and set budget alerts; alerts do not cap spending. A one-instance limit
  reduces scaling but does not guarantee free usage.
- For custom domains, follow [Google's mapping guide](https://cloud.google.com/run/docs/mapping-custom-domains).
