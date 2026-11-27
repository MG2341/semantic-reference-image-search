from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import onnxruntime as ort
from numpy.typing import NDArray
from PIL import Image
from tokenizers import Tokenizer

MAX_TEXT_TOKENS = 77


class OnnxClipEncoder:
    """CLIP text and image encoders backed by ONNX Runtime.

    Files are produced by export_onnx_model.py. The text model loads eagerly;
    the vision model loads on the first image search to shorten cold starts.
    """

    def __init__(self, directory: Path, model_name: str, model_revision: str) -> None:
        directory = Path(directory)
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if (
            manifest["model_name"] != model_name
            or manifest["model_revision"] != model_revision
        ):
            raise RuntimeError(
                f"ONNX model {manifest['model_name']}@{manifest['model_revision']} "
                f"does not match configured {model_name}@{model_revision}; "
                "re-export it with the configured model."
            )
        self._directory = directory
        self._tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self._tokenizer.no_padding()
        self._tokenizer.enable_truncation(max_length=MAX_TEXT_TOKENS)

        config = json.loads(
            (directory / "preprocessor_config.json").read_text(encoding="utf-8")
        )
        size = config["size"]
        self._resize_shortest_edge = size["shortest_edge"] if isinstance(size, dict) else size
        crop = config["crop_size"]
        self._crop_size = crop["height"] if isinstance(crop, dict) else crop
        self._mean = np.asarray(config["image_mean"], dtype=np.float32)[:, None, None]
        self._std = np.asarray(config["image_std"], dtype=np.float32)[:, None, None]

        self._text_session = self._create_session("text_model.onnx")
        self._vision_session: ort.InferenceSession | None = None
        self._vision_lock = threading.Lock()

    def _create_session(self, filename: str) -> ort.InferenceSession:
        return ort.InferenceSession(
            str(self._directory / filename), providers=["CPUExecutionProvider"]
        )

    def _vision(self) -> ort.InferenceSession:
        with self._vision_lock:
            if self._vision_session is None:
                self._vision_session = self._create_session("vision_model.onnx")
            return self._vision_session

    def encode_text(self, text: str) -> NDArray[np.float32]:
        ids = np.asarray([self._tokenizer.encode(text).ids], dtype=np.int64)
        (embedding,) = self._text_session.run(
            None, {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        )
        return _normalize(embedding[0])

    def preprocess_image(self, image: Image.Image) -> NDArray[np.float32]:
        image = image.convert("RGB")
        width, height = image.size
        short, long = min(width, height), max(width, height)
        new_long = int(self._resize_shortest_edge * long / short)
        new_size = (
            (new_long, self._resize_shortest_edge)
            if width >= height
            else (self._resize_shortest_edge, new_long)
        )
        image = image.resize(new_size, resample=Image.Resampling.BICUBIC)
        width, height = image.size
        left = (width - self._crop_size) // 2
        top = (height - self._crop_size) // 2
        image = image.crop((left, top, left + self._crop_size, top + self._crop_size))
        pixels = np.asarray(image, dtype=np.float32).transpose(2, 0, 1) / 255.0
        return ((pixels - self._mean) / self._std).astype(np.float32)

    def encode_image(self, image: Image.Image) -> NDArray[np.float32]:
        pixels = self.preprocess_image(image)[None]
        (embedding,) = self._vision().run(None, {"pixel_values": pixels})
        return _normalize(embedding[0])


def _normalize(vector: NDArray[np.float32]) -> NDArray[np.float32]:
    return (vector / np.linalg.norm(vector)).astype(np.float32)
