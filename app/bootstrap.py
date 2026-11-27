from __future__ import annotations

import sqlite3

from app.config import (
    GCS_DATABASE_BUCKET,
    GCS_DATABASE_OBJECT,
    MODEL_NAME,
    MODEL_REVISION,
    ONNX_MODEL_DIR,
    SEARCH_SNAPSHOT_DIR,
    SQLITE_DB_PATH,
)
from app.db.sqlite import init_db


def initialize_database() -> None:
    if SEARCH_SNAPSHOT_DIR:
        return
    _download_database_from_gcs()
    print("Opening SQLite database...", flush=True)
    try:
        init_db()
    except sqlite3.Error as error:
        raise RuntimeError(
            "Could not initialize the SQLite database. Check SQLITE_DB_PATH "
            "and its parent directory."
        ) from error


def _download_database_from_gcs() -> None:
    if not GCS_DATABASE_BUCKET and not GCS_DATABASE_OBJECT:
        return
    if not GCS_DATABASE_BUCKET or not GCS_DATABASE_OBJECT:
        raise RuntimeError(
            "Set both GCS_DATABASE_BUCKET and GCS_DATABASE_OBJECT to load "
            "the SQLite database from Cloud Storage."
        )

    from google.cloud import storage

    SQLITE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    print(
        "Downloading SQLite database from "
        f"gs://{GCS_DATABASE_BUCKET}/{GCS_DATABASE_OBJECT}...",
        flush=True,
    )
    blob = (
        storage.Client()
        .bucket(GCS_DATABASE_BUCKET)
        .blob(GCS_DATABASE_OBJECT)
    )
    blob.download_to_filename(str(SQLITE_DB_PATH))


def load_onnx_encoder():
    from app.services.onnx_encoder import OnnxClipEncoder

    print("Loading ONNX CLIP encoder...", flush=True)
    return OnnxClipEncoder(ONNX_MODEL_DIR, MODEL_NAME, MODEL_REVISION)


def load_clip_model():
    import torch
    from transformers import CLIPModel, CLIPProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP model on {device}...", flush=True)
    model = CLIPModel.from_pretrained(
        MODEL_NAME, revision=MODEL_REVISION
    ).to(device)
    model.eval()
    processor = CLIPProcessor.from_pretrained(
        MODEL_NAME, revision=MODEL_REVISION
    )
    return model, processor
