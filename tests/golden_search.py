"""Golden-master check: record or verify what the real web app returns over HTTP.

Uses the real ONNX model (onnx_model/) and the real snapshot (search_snapshot/),
so it only runs on a machine that has both. It drives the app through its HTTP
routes, so refactoring the code behind them must not change a single result.

    python tests/golden_search.py --record   # save today's behaviour (do this once)
    python tests/golden_search.py --check    # compare against the saved behaviour
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = Path(__file__).with_name("golden") / "search_golden.json"
TOP_K = 10
SCORE_TOLERANCE = 2e-4


def _synthetic_images() -> list[bytes]:
    rng = np.random.default_rng(0)
    sizes = [(224, 224), (300, 200), (200, 300), (640, 480), (480, 640),
             (1000, 700), (257, 911), (911, 257), (512, 512), (333, 500)]
    images = []
    for width, height in sizes:
        noise = rng.integers(0, 256, (height, width, 3), dtype=np.uint8)
        gradient = np.linspace(0, 255, width, dtype=np.uint8)[None, :, None].repeat(height, 0).repeat(3, 2)
        for array in (noise, ((noise.astype(np.uint16) + gradient) // 2).astype(np.uint8)):
            buffer = io.BytesIO()
            Image.fromarray(array).save(buffer, format="PNG")
            images.append(buffer.getvalue())
    return images


def _summary(response) -> dict:
    entry = {"status": response.status_code}
    if response.status_code == 200:
        body = response.json()
        entry["ids"] = [item["id"] for item in body]
        entry["scores"] = [round(item["score"], 5) for item in body]
    elif response.status_code in (400, 415):
        entry["detail"] = response.json().get("detail")
    return entry


def collect() -> dict:
    os.environ.update(
        ENCODER="onnx",
        SEARCH_SNAPSHOT_DIR=str(ROOT / "search_snapshot"),
        ONNX_MODEL_DIR=str(ROOT / "onnx_model"),
    )
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    from fastapi.testclient import TestClient
    from test_queries import QUERIES

    import web

    png = _synthetic_images()
    result: dict = {"top_k": TOP_K, "text": [], "image": [], "edge_cases": {}}
    with TestClient(web.app, raise_server_exceptions=False) as client:
        for query in QUERIES:
            response = client.get("/search", params={"q": query, "k": TOP_K})
            result["text"].append({"query": query[:60], **_summary(response)})

        for position, data in enumerate(png):
            response = client.post(
                "/search/image", params={"k": TOP_K}, files={"file": (f"synthetic-{position}.png", data, "image/png")}
            )
            result["image"].append({"image": position, **_summary(response)})

        sample = client.get("/search", params={"q": "a stormy sea at night", "k": 3}).json()
        result["contract_sample"] = [{**item, "score": round(item["score"], 5)} for item in sample]

        edge = result["edge_cases"]
        edge["text k=0"] = _summary(client.get("/search", params={"q": "cat", "k": 0}))
        edge["text k=101"] = _summary(client.get("/search", params={"q": "cat", "k": 101}))
        edge["text k=100"] = _summary(client.get("/search", params={"q": "cat", "k": 100}))
        edge["text empty"] = _summary(client.get("/search", params={"q": ""}))
        edge["text blank"] = _summary(client.get("/search", params={"q": "   "}))
        edge["text missing q"] = _summary(client.get("/search"))
        edge["image is text file"] = _summary(
            client.post("/search/image", files={"file": ("a.txt", b"hello", "text/plain")})
        )
        edge["image corrupt png"] = _summary(
            client.post("/search/image", files={"file": ("a.png", b"not a png", "image/png")})
        )
        edge["image k=0"] = _summary(
            client.post("/search/image", params={"k": 0}, files={"file": ("a.png", png[0], "image/png")})
        )
        edge["warmup"] = {"status": client.post("/api/warmup-image").status_code}
        page = client.get("/")
        edge["home page"] = {"status": page.status_code, "content_type": page.headers["content-type"]}
    return result


def compare(expected: dict, actual: dict) -> list[str]:
    problems = []
    for section in ("text", "image"):
        if len(expected[section]) != len(actual[section]):
            problems.append(f"{section}: {len(expected[section])} cases expected, {len(actual[section])} found")
            continue
        for want, got in zip(expected[section], actual[section]):
            label = f"{section} {want.get('query') or want.get('image')!r}"
            problems += _compare_entry(label, want, got)
    for name, want in expected["edge_cases"].items():
        problems += _compare_entry(f"edge case {name!r}", want, actual["edge_cases"].get(name, {}))
    if expected["contract_sample"] != actual["contract_sample"]:
        wanted, found = expected["contract_sample"], actual["contract_sample"]
        same_scores = len(wanted) == len(found) and all(
            abs(a["score"] - b["score"]) <= SCORE_TOLERANCE for a, b in zip(wanted, found)
        )
        without_score = lambda items: [{k: v for k, v in item.items() if k != "score"} for item in items]  # noqa: E731
        if not same_scores or without_score(wanted) != without_score(found):
            problems.append("API response shape or content changed (contract_sample)")
    return problems


def _compare_entry(label: str, want: dict, got: dict) -> list[str]:
    for key in ("status", "ids", "detail", "content_type"):
        if want.get(key) != got.get(key):
            return [f"{label}: {key} changed: {want.get(key)!r} -> {got.get(key)!r}"]
    if "scores" in want:
        worst = max(abs(a - b) for a, b in zip(want["scores"], got["scores"]))
        if worst > SCORE_TOLERANCE:
            return [f"{label}: a score moved by {worst:.6f}"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()

    actual = collect()
    if args.record:
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(actual, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        total = len(actual["text"]) + len(actual["image"]) + len(actual["edge_cases"])
        print(f"Recorded {total} cases to {GOLDEN}")
        return 0

    problems = compare(json.loads(GOLDEN.read_text(encoding="utf-8")), actual)
    for problem in problems[:20]:
        print("MISMATCH:", problem)
    total = len(actual["text"]) + len(actual["image"]) + len(actual["edge_cases"])
    print(f"{total - len(problems)} of {total} cases match" if problems else f"All {total} cases match.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
