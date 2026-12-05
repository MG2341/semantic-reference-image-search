"""Record query vectors and top-10 IDs from the CURRENT PyTorch encoder.

Run before changing the encoder. Writes baseline/baseline.npz and
baseline/baseline.json (git-ignored).
"""
from __future__ import annotations

import json
import time

import numpy as np
from _common import ROOT, TOP_K, top_ids
from test_queries import QUERIES

OUTPUT = ROOT / "baseline"


def main() -> None:
    from backend.bootstrap import load_clip_model
    from backend.encoders.torch_encoder import get_text_embedding
    from backend.search.search_snapshot import load_snapshot

    indexes = load_snapshot(ROOT / "search_snapshot")
    model, processor = load_clip_model()
    dimensions = next(iter(indexes))

    vectors = np.full((len(QUERIES), dimensions), np.nan, dtype=np.float32)
    top = np.full((len(QUERIES), TOP_K), -1, dtype=np.int64)
    records = []
    for position, query in enumerate(QUERIES):
        started = time.perf_counter()
        try:
            vector = get_text_embedding(model, processor, query)[0].numpy()
        except Exception as error:  # long inputs are expected to fail today
            records.append({"query": query[:60], "error": f"{type(error).__name__}: {error}"[:120]})
            continue
        elapsed_ms = (time.perf_counter() - started) * 1000
        vectors[position] = vector
        top[position] = top_ids(indexes, vector)
        records.append({"query": query[:60], "latency_ms": round(elapsed_ms, 2)})

    OUTPUT.mkdir(exist_ok=True)
    np.savez(
        OUTPUT / "baseline.npz",
        queries=np.asarray(QUERIES, dtype=object),
        vectors=vectors,
        top_ids=top,
    )
    (OUTPUT / "baseline.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
    failed = [record for record in records if "error" in record]
    print(f"Saved {len(QUERIES) - len(failed)} of {len(QUERIES)} queries to {OUTPUT}")
    for record in failed:
        print("FAILED:", record)


if __name__ == "__main__":
    main()
