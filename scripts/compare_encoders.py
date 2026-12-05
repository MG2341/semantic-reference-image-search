"""Compare PyTorch and ONNX query encoders; writes reports/onnx_comparison.md.

Needs torch, transformers and an exported onnx_model/ (scripts/export_onnx.py,
add --int8 to include the int8 text model). Exits non-zero if the float32 ONNX
encoder falls below cosine 0.999 or changes any top-10 result.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from _common import ROOT, TOP_K, top_ids
from PIL import Image
from test_queries import QUERIES

MIN_COSINE = 0.999
INT8_MIN_COSINE = 0.99
INT8_MIN_OVERLAP = 9.0


def _synthetic_images() -> list[Image.Image]:
    rng = np.random.default_rng(0)
    images = []
    for width, height in [(224, 224), (300, 200), (200, 300), (640, 480), (480, 640),
                          (1000, 700), (257, 911), (911, 257), (512, 512), (333, 500)]:
        noise = rng.integers(0, 256, (height, width, 3), dtype=np.uint8)
        gradient = np.linspace(0, 255, width, dtype=np.uint8)[None, :, None].repeat(height, 0).repeat(3, 2)
        images.append(Image.fromarray(noise))
        images.append(Image.fromarray(((noise.astype(np.uint16) + gradient) // 2).astype(np.uint8)))
    return images


def _timed(function, items):
    vectors, latencies = [], []
    for item in items:
        started = time.perf_counter()
        vectors.append(np.asarray(function(item), dtype=np.float32).reshape(-1))
        latencies.append((time.perf_counter() - started) * 1000)
    return np.stack(vectors), latencies


def _score(reference, candidate, indexes):
    cosines = np.sum(reference * candidate, axis=1) / (
        np.linalg.norm(reference, axis=1) * np.linalg.norm(candidate, axis=1)
    )
    overlaps, identical = [], 0
    for ref, cand in zip(reference, candidate):
        ref_top, cand_top = top_ids(indexes, ref), top_ids(indexes, cand)
        overlaps.append(len(set(ref_top) & set(cand_top)))
        identical += ref_top == cand_top
    return cosines, overlaps, identical


def _row(name, cosines, overlaps, identical, latencies, total):
    return (
        f"| {name} | {cosines.mean():.6f} | {cosines.min():.6f} | {statistics.mean(overlaps):.2f} / {TOP_K} | "
        f"{identical} / {total} | {statistics.median(latencies):.1f} | {statistics.mean(latencies):.1f} |"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--onnx-dir", type=Path, default=ROOT / "onnx_model")
    parser.add_argument("--snapshot-dir", type=Path, default=ROOT / "search_snapshot")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "onnx_comparison.md")
    args = parser.parse_args()

    from backend.bootstrap import load_clip_model
    from backend.config import MODEL_NAME, MODEL_REVISION
    from backend.encoders import onnx_encoder, torch_encoder
    from backend.search.search_snapshot import load_snapshot

    indexes = load_snapshot(args.snapshot_dir)
    torch_model, torch_processor = load_clip_model()
    torch_text = lambda text: torch_encoder.get_text_embedding(torch_model, torch_processor, text)[0].numpy()
    torch_image = lambda image: torch_encoder.get_image_embedding(torch_model, torch_processor, image)[0].numpy()

    images = _synthetic_images()
    torch_vectors, torch_latency = _timed(torch_text, QUERIES)
    torch_image_vectors, torch_image_latency = _timed(torch_image, images)

    variants = [("ONNX float32", "text_model.onnx")]
    if (args.onnx_dir / "text_model.int8.onnx").exists():
        variants.append(("ONNX int8", "text_model.int8.onnx"))

    rows, failures, int8_stats = [], [], None
    total = len(QUERIES)
    reference = _score(torch_vectors, torch_vectors, indexes)
    rows.append(_row("PyTorch (reference)", *reference[:1], reference[1], reference[2], torch_latency, total))
    for name, filename in variants:
        model, processor = onnx_encoder.load_onnx_encoder(
            args.onnx_dir, MODEL_NAME, MODEL_REVISION, cache_size=0, text_model=filename
        )
        vectors, latency = _timed(
            lambda text: onnx_encoder.get_text_embedding(model, processor, text)[0], QUERIES
        )
        cosines, overlaps, identical = _score(torch_vectors, vectors, indexes)
        rows.append(_row(name, cosines, overlaps, identical, latency, total))
        if filename == "text_model.onnx":
            for position in np.flatnonzero(cosines < MIN_COSINE):
                failures.append(f"cosine {cosines[position]:.5f} for query {QUERIES[position][:50]!r}")
            if identical != total:
                failures.append(f"top-10 differs for {total - identical} queries")
        else:
            int8_stats = (cosines.mean(), statistics.mean(overlaps))

    model, processor = onnx_encoder.load_onnx_encoder(args.onnx_dir, MODEL_NAME, MODEL_REVISION, cache_size=0)
    image_vectors, image_latency = _timed(
        lambda image: onnx_encoder.get_image_embedding(model, processor, image)[0], images
    )
    image_cosines, image_overlaps, image_identical = _score(torch_image_vectors, image_vectors, indexes)
    image_row = _row("ONNX float32 image tower", image_cosines, image_overlaps, image_identical, image_latency, len(images))
    torch_image_row = f"| PyTorch image tower (latency only) | | | | | {statistics.median(torch_image_latency):.1f} | {statistics.mean(torch_image_latency):.1f} |"
    if image_cosines.min() < MIN_COSINE:
        failures.append(f"image cosine {image_cosines.min():.5f}")
    if image_identical != len(images):
        failures.append(f"image top-10 differs for {len(images) - image_identical} images")

    if int8_stats is None:
        int8_note = "int8 was not evaluated (run `scripts/export_onnx.py --int8`); keep float32."
    elif int8_stats[0] >= INT8_MIN_COSINE and int8_stats[1] >= INT8_MIN_OVERLAP:
        int8_note = "int8 meets the thresholds (mean cosine >= 0.99 and mean top-10 overlap >= 9/10); it can be recommended."
    else:
        int8_note = (
            f"int8 misses the thresholds (mean cosine {int8_stats[0]:.4f} < 0.99 or mean overlap "
            f"{int8_stats[1]:.2f} < 9/10): keep float32."
        )

    header = "| Encoder | Cosine mean | Cosine min | Top-10 overlap (mean) | Identical top-10 | Median ms | Mean ms |\n|---|---|---|---|---|---|---|"
    report = "\n".join([
        "# ONNX vs PyTorch comparison",
        "",
        f"Model `{MODEL_NAME}@{MODEL_REVISION}`, {total} text queries, {len(images)} synthetic images, "
        "top-10 ranked against the stored matrix. Cosine and overlap are relative to the PyTorch vector; "
        "latency is encoder-only, single request, CPU, ONNX query cache disabled.",
        "",
        "## Text queries",
        "",
        header,
        *rows,
        "",
        "## Image tower",
        "",
        header,
        image_row,
        torch_image_row,
        "",
        "## int8",
        "",
        int8_note,
        "",
        "## Result",
        "",
        "FAILED: " + "; ".join(failures) if failures else "PASSED: float32 cosine >= 0.999 and identical top-10 for every query and image.",
        "",
    ])
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8")
    print(report)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
