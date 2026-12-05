"""Export the CLIP text and image towers (with projections) to ONNX float32.

Dev-only: needs torch and transformers. Writes, into --output (git-ignored):
text_model.onnx, vision_model.onnx, tokenizer.json, preprocessor_config.json
and manifest.json (model name, revision, opset, file checksums).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import torch
import transformers
from _common import ROOT
from huggingface_hub import hf_hub_download
from transformers import CLIPTextModelWithProjection, CLIPVisionModelWithProjection

from backend.config import MODEL_NAME, MODEL_REVISION

OPSET = 17


class _Text(torch.nn.Module):
    def __init__(self, model: CLIPTextModelWithProjection) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        return self.model(input_ids=input_ids, attention_mask=attention_mask).text_embeds


class _Vision(torch.nn.Module):
    def __init__(self, model: CLIPVisionModelWithProjection) -> None:
        super().__init__()
        self.model = model

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        return self.model(pixel_values=pixel_values).image_embeds


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export(model_name: str, revision: str, output: Path, int8: bool) -> None:
    output.mkdir(parents=True, exist_ok=True)
    text = CLIPTextModelWithProjection.from_pretrained(model_name, revision=revision).eval()
    vision = CLIPVisionModelWithProjection.from_pretrained(model_name, revision=revision).eval()
    image_size = vision.config.image_size

    token_ids = torch.tensor([[49406, 320, 2368, 49407]])
    with torch.no_grad():
        torch.onnx.export(
            _Text(text).eval(),
            (token_ids, torch.ones_like(token_ids)),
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
            _Vision(vision).eval(),
            (torch.zeros(1, 3, image_size, image_size),),
            str(output / "vision_model.onnx"),
            input_names=["pixel_values"],
            output_names=["embedding"],
            dynamic_axes={"pixel_values": {0: "batch"}, "embedding": {0: "batch"}},
            opset_version=OPSET,
            dynamo=False,
        )

    for name in ("tokenizer.json", "preprocessor_config.json"):
        shutil.copyfile(hf_hub_download(model_name, name, revision=revision), output / name)

    files = ["text_model.onnx", "vision_model.onnx", "tokenizer.json", "preprocessor_config.json"]
    if int8:
        from onnxruntime.quantization import QuantType, quantize_dynamic

        quantize_dynamic(
            output / "text_model.onnx",
            output / "text_model.int8.onnx",
            weight_type=QuantType.QInt8,
        )
        files.append("text_model.int8.onnx")

    manifest = {
        "model_name": model_name,
        "model_revision": revision,
        "opset": OPSET,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "sha256": {name: _sha256(output / name) for name in files},
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"Exported {model_name}@{revision} to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "onnx_model")
    parser.add_argument("--model-name", default=MODEL_NAME)
    parser.add_argument("--model-revision", default=MODEL_REVISION)
    parser.add_argument("--int8", action="store_true", help="also write text_model.int8.onnx")
    args = parser.parse_args()
    export(args.model_name, args.model_revision, args.output, args.int8)


if __name__ == "__main__":
    main()
