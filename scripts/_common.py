from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOP_K = 10


def top_ids(indexes, vector, k: int = TOP_K) -> list[int]:
    """Rank like backend.search.index.search_index, without the metadata lookup."""
    query = np.asarray(vector, dtype=np.float32)
    query = query / np.linalg.norm(query)
    index = indexes[len(query)]
    order = np.argsort(-(index.vectors @ query), kind="stable")[:k]
    return [int(index.ids[position]) for position in order]
