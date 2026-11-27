"""Export the CLIP text and vision encoders to ONNX for the web server.

Run in an environment with torch and transformers installed. The web server
only needs the files written here plus onnxruntime, tokenizers, numpy and
Pillow.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import hf_hub_download
from PIL import Image
from transformers import CLIPModel, CLIPTokenizerFast

from app.config import MODEL_NAME, MODEL_REVISION
from app.services.onnx_encoder import OnnxClipEncoder

OPSET = 17
PARITY_MIN_COSINE = 0.9999
PARITY_TEXTS = ("a cat", "a rainy street at night, oil painting", "x " * 200)


def _embedding(output: object) -> torch.Tensor:
    pooled = getattr(output, "pooler_output", None)
    return output if pooled is None else pooled


class _TextTower(torch.nn.Module):
    def __init__(self, model: CLIPModel) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        return _embedding(
            self.model.get_text_features(input_ids=input_ids, attention_mask=attention_mask)
        )


class _VisionTower(torch.nn.Module):
    def __init__(self, model: CLIPModel) -> None:
        super().__init__()
        self.model = model

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        return _embedding(self.model.get_image_features(pixel_values=pixel_values))


def export(model_name: str, revision: str, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    model = CLIPModel.from_pretrained(model_name, revision=revision).eval()
    tokenizer = CLIPTokenizerFast.from_pretrained(model_name, revision=revision)
    size = model.config.vision_config.image_size

    text_inputs = tokenizer(["a cat"], return_tensors="pt", padding=True)
    with torch.no_grad():
        torch.onnx.export(
            _TextTower(model).eval(),
            (text_inputs["input_ids"], text_inputs["attention_mask"]),
            str(output / "text_model.onnx"),
            input_names=["input_ids", "attention_mask"],
            output_names=["embedding"],
            dynamic_axes={
                "input_ids": {0: "batch", 1: "sequence"},
                "attention_mask": {0: "batch", 1: "sequence"},
                "embedding": {0: "batch"},
            },
            opset_version=OPSET,
            dynamo=False,
        )
        torch.onnx.export(
            _VisionTower(model).eval(),
            (torch.zeros(1, 3, size, size),),
            str(output / "vision_model.onnx"),
            input_names=["pixel_values"],
            output_names=["embedding"],
            dynamic_axes={"pixel_values": {0: "batch"}, "embedding": {0: "batch"}},
            opset_version=OPSET,
            dynamo=False,
        )

    for name in ("tokenizer.json", "preprocessor_config.json"):
        shutil.copyfile(
            hf_hub_download(model_name, name, revision=revision), output / name
        )
    (output / "manifest.json").write_text(
        json.dumps({"model_name": model_name, "model_revision": revision}),
        encoding="utf-8",
    )
    _check_parity(model, tokenizer, output, model_name, revision)
    print(f"ONNX model exported to {output}", flush=True)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def _check_parity(
    model: CLIPModel,
    tokenizer: CLIPTokenizerFast,
    output: Path,
    model_name: str,
    revision: str,
) -> None:
    """Fail the export if ONNX embeddings drift from the PyTorch model."""
    encoder = OnnxClipEncoder(output, model_name, revision)
    rng = np.random.default_rng(0)
    image = Image.fromarray(rng.integers(0, 256, (300, 420, 3), dtype=np.uint8))
    with torch.no_grad():
        for text in PARITY_TEXTS:
            inputs = tokenizer([text], return_tensors="pt", truncation=True)
            expected = _embedding(model.get_text_features(**inputs))[0].numpy()
            cosine = _cosine(expected, encoder.encode_text(text))
            if cosine < PARITY_MIN_COSINE:
                raise RuntimeError(f"Text parity failed ({cosine:.6f}) for {text[:30]!r}")

        pixels = torch.from_numpy(encoder.preprocess_image(image))[None]
        expected = _embedding(model.get_image_features(pixel_values=pixels))[0].numpy()
        cosine = _cosine(expected, encoder.encode_image(image))
        if cosine < PARITY_MIN_COSINE:
            raise RuntimeError(f"Image parity failed ({cosine:.6f})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("onnx_model"))
    parser.add_argument("--model-name", default=MODEL_NAME)
    parser.add_argument("--model-revision", default=MODEL_REVISION)
    args = parser.parse_args()
    export(args.model_name, args.model_revision, args.output)


if __name__ == "__main__":
    main()
