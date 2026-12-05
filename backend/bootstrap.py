from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any, NamedTuple

from backend.config import (
    ENCODER,
    MODEL_NAME,
    MODEL_REVISION,
    ONNX_MODEL_DIR,
    QUERY_CACHE_SIZE,
    SEARCH_SNAPSHOT_DIR,
)
from backend.storage.sqlite import init_db


def _encoder_already_loaded() -> None:
    pass


class Encoder(NamedTuple):
    """A query encoder backend; both backends share one call shape."""

    model: Any
    processor: Any
    get_text_embedding: Callable[..., Any]
    get_image_embedding: Callable[..., Any]
    manifest: dict | None = None
    warmup_image: Callable[[], None] = _encoder_already_loaded
    warmup_text: Callable[[], None] = _encoder_already_loaded


def load_encoder(kind: str = ENCODER) -> Encoder:
    if kind == "onnx":
        from backend.encoders import onnx_encoder

        model, processor = onnx_encoder.load_onnx_encoder(
            ONNX_MODEL_DIR, MODEL_NAME, MODEL_REVISION, QUERY_CACHE_SIZE
        )
        return Encoder(
            model,
            processor,
            onnx_encoder.get_text_embedding,
            onnx_encoder.get_image_embedding,
            model.manifest,
            model.warmup_image,
            model.warmup_text,
        )
    if kind == "torch":
        from backend.encoders import torch_encoder

        model, processor = load_clip_model()
        return Encoder(
            model,
            processor,
            torch_encoder.get_text_embedding,
            torch_encoder.get_image_embedding,
        )
    raise ValueError(f"ENCODER must be 'onnx' or 'torch', got {kind!r}")


def initialize_database() -> None:
    if SEARCH_SNAPSHOT_DIR:
        return
    print("Opening SQLite database...", flush=True)
    try:
        init_db()
    except sqlite3.Error as error:
        raise RuntimeError(
            "Could not initialize the SQLite database. Check SQLITE_DB_PATH "
            "and its parent directory."
        ) from error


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
