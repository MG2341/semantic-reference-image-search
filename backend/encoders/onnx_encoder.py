"""CLIP encoders backed by ONNX Runtime (no PyTorch or Transformers).

Exposes get_text_embedding / get_image_embedding with the same call shape as
backend.encoders.torch_encoder: (model, processor, input) -> float32 array of
shape (1, dimensions), L2-normalized. The files come from scripts/export_onnx.py.
"""
from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import onnxruntime as ort
from numpy.typing import NDArray
from PIL import Image
from tokenizers import Tokenizer

from backend.startup_log import log

MAX_TEXT_TOKENS = 77


class _LazySession:
    def __init__(self, path: Path, name: str) -> None:
        self._path = path
        self._name = name
        self._session: ort.InferenceSession | None = None
        self._lock = threading.Lock()

    def get(self) -> ort.InferenceSession:
        with self._lock:
            if self._session is None:
                started = time.perf_counter()
                self._session = _create_session(self._path)
                log(f"{self._name} session ready (loaded in {time.perf_counter() - started:.2f}s)")
            return self._session


class OnnxModel:
    """Lazily loaded ONNX sessions and a small LRU cache of text embeddings."""

    def __init__(self, directory: Path, manifest: dict, cache_size: int, text_model: str = "text_model.onnx") -> None:
        self.manifest = manifest
        self._text_session = _LazySession(directory / text_model, "text")
        self._vision_session = _LazySession(directory / "vision_model.onnx", "vision")
        self._cache: OrderedDict[str, NDArray[np.float32]] = OrderedDict()
        self._cache_size = cache_size
        self._cache_lock = threading.Lock()

    @property
    def text_session(self) -> ort.InferenceSession:
        return self._text_session.get()

    @property
    def vision_session(self) -> ort.InferenceSession:
        return self._vision_session.get()

    def warmup_text(self) -> None:
        _ = self.text_session

    def warmup_image(self) -> None:
        _ = self.vision_session

    def cached(self, text: str) -> NDArray[np.float32] | None:
        with self._cache_lock:
            if text in self._cache:
                self._cache.move_to_end(text)
                return self._cache[text]
        return None

    def remember(self, text: str, embedding: NDArray[np.float32]) -> None:
        if self._cache_size < 1:
            return
        embedding.setflags(write=False)
        with self._cache_lock:
            self._cache[text] = embedding
            self._cache.move_to_end(text)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)


class OnnxProcessor:
    """Tokenizer and CLIP image preprocessing (Pillow + NumPy only)."""

    def __init__(self, directory: Path) -> None:
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=MAX_TEXT_TOKENS)

        config = json.loads((directory / "preprocessor_config.json").read_text(encoding="utf-8"))
        size = config["size"]
        crop = config["crop_size"]
        self.shortest_edge = size["shortest_edge"] if isinstance(size, dict) else size
        self.crop_size = crop["height"] if isinstance(crop, dict) else crop
        self.mean = np.asarray(config["image_mean"], dtype=np.float32)[:, None, None]
        self.std = np.asarray(config["image_std"], dtype=np.float32)[:, None, None]

    def preprocess_image(self, image: Image.Image) -> NDArray[np.float32]:
        image = image.convert("RGB")
        width, height = image.size
        short, long = min(width, height), max(width, height)
        new_long = int(self.shortest_edge * long / short)
        new_size = (new_long, self.shortest_edge) if width >= height else (self.shortest_edge, new_long)
        image = image.resize(new_size, resample=Image.Resampling.BICUBIC)
        width, height = image.size
        left = (width - self.crop_size) // 2
        top = (height - self.crop_size) // 2
        image = image.crop((left, top, left + self.crop_size, top + self.crop_size))
        pixels = np.asarray(image, dtype=np.float32).transpose(2, 0, 1) / 255.0
        return ((pixels - self.mean) / self.std).astype(np.float32)


def _create_session(path: Path) -> ort.InferenceSession:
    return ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])


def load_onnx_encoder(
    directory: Path,
    model_name: str,
    model_revision: str,
    cache_size: int = 256,
    text_model: str = "text_model.onnx",
) -> tuple[OnnxModel, OnnxProcessor]:
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["model_name"] != model_name or manifest["model_revision"] != model_revision:
        raise RuntimeError(
            f"ONNX model {manifest['model_name']}@{manifest['model_revision']} does not match "
            f"configured {model_name}@{model_revision}; re-export it with scripts/export_onnx.py."
        )
    processor = OnnxProcessor(directory)
    log("tokenizer loaded")
    if not (directory / text_model).is_file():
        raise FileNotFoundError(f"ONNX text model not found: {directory / text_model}")
    return OnnxModel(directory, manifest, cache_size, text_model), processor


def _normalize(embedding: NDArray[np.float32]) -> NDArray[np.float32]:
    norm = np.linalg.norm(embedding, axis=-1, keepdims=True)
    return (embedding / norm).astype(np.float32)


def get_text_embedding(model: OnnxModel, processor: OnnxProcessor, text: str) -> NDArray[np.float32]:
    cached = model.cached(text)
    if cached is not None:
        return cached
    ids = np.asarray([processor.tokenizer.encode(text).ids], dtype=np.int64)
    (embedding,) = model.text_session.run(
        None, {"input_ids": ids, "attention_mask": np.ones_like(ids)}
    )
    embedding = _normalize(embedding)
    model.remember(text, embedding)
    return embedding


def get_image_embedding(model: OnnxModel, processor: OnnxProcessor, image: Image.Image) -> NDArray[np.float32]:
    pixels = processor.preprocess_image(image)[None]
    (embedding,) = model.vision_session.run(None, {"pixel_values": pixels})
    return _normalize(embedding)
