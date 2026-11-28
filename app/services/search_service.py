from __future__ import annotations

import math
from collections.abc import Sequence


def normalize_embedding(
    vector: Sequence[float], name: str = "embedding"
) -> tuple[float, ...]:
    values = tuple(float(value) for value in vector)
    norm = embedding_norm(values)
    if norm == 0:
        raise ValueError(f"{name} must not be a zero vector")
    return tuple(value / norm for value in values)


def embedding_norm(vector: Sequence[float]) -> float:
    return math.sqrt(sum(float(value) * float(value) for value in vector))
