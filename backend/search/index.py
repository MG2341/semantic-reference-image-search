from __future__ import annotations

import json
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from sqlite3 import Connection, Row

import numpy as np
from numpy.typing import NDArray

from backend.config import MODEL_NAME, MODEL_REVISION
from backend.search.search_service import normalize_embedding
from backend.storage.sqlite import get_connection, thumbnail_dimensions_sql


@dataclass(frozen=True)
class SearchMatch:
    id: int
    title: str | None
    artist: str | None
    date: str | None
    image_url: str
    thumbnail_url: str | None
    met_page_url: str | None
    credit_line: str | None
    score: float
    museum: str | None = None
    object_name: str | None = None
    medium: str | None = None
    dimensions: str | None = None
    height: str | None = None
    width: str | None = None
    department: str | None = None
    classification: str | None = None
    culture: str | None = None
    period: str | None = None
    dynasty: str | None = None
    reign: str | None = None
    country: str | None = None
    accession_number: str | None = None
    is_public_domain: bool | None = None
    thumbnail_width: int | None = None
    thumbnail_height: int | None = None


@dataclass(frozen=True)
class SearchIndex:
    ids: NDArray[np.int64]
    vectors: NDArray[np.float32]


def load_search_index() -> dict[int, SearchIndex]:
    with closing(get_connection()) as connection:
        return load_search_index_from_connection(connection)


def load_search_index_from_connection(connection: Connection) -> dict[int, SearchIndex]:
    grouped_ids: dict[int, list[int]] = {}
    grouped_vectors: dict[int, list[NDArray[np.float32]]] = {}
    zero_vectors = 0
    rows = connection.execute(
        """
            SELECT images.id, embeddings.dimensions, embeddings.vector
            FROM images
            JOIN embeddings ON embeddings.image_id = images.id
            WHERE embeddings.model_name = ?
              AND embeddings.model_revision = ?
        """,
        (MODEL_NAME, MODEL_REVISION),
    )
    for row in rows:
        vector = np.asarray(json.loads(row["vector"]), dtype=np.float32)
        if vector.ndim != 1 or row["dimensions"] != len(vector):
            print(f"Skipping image {row['id']}: invalid embedding dimensions", flush=True)
            continue
        norm = np.linalg.norm(vector)
        if norm == 0:
            zero_vectors += 1
            continue
        if not np.isfinite(norm):
            raise ValueError(f"Invalid embedding values for image {row['id']}")
        dimensions = len(vector)
        grouped_ids.setdefault(dimensions, []).append(row["id"])
        grouped_vectors.setdefault(dimensions, []).append(vector / norm)

    if zero_vectors:
        print(f"Skipped {zero_vectors} zero-vector embeddings.", flush=True)
    return {
        dimensions: SearchIndex(
            ids=np.asarray(ids, dtype=np.int64),
            vectors=np.stack(grouped_vectors[dimensions]),
        )
        for dimensions, ids in grouped_ids.items()
    }


def search_index(
    embedding: Sequence[float],
    k: int,
    indexes: dict[int, SearchIndex],
    allowed_ids: set[int] | None = None,
) -> list[SearchMatch]:
    if k < 1:
        raise ValueError("k must be at least 1")
    query = np.asarray(normalize_embedding(embedding, "query_embedding"), dtype=np.float32)
    if not np.all(np.isfinite(query)):
        raise ValueError("query_embedding must contain finite values")

    for dimensions, index in indexes.items():
        if dimensions != len(query):
            raise ValueError(f"Embedding dimension mismatch for image {index.ids[0]}")
    if not indexes:
        return []

    index = indexes[len(query)]
    if allowed_ids is None:
        candidate_ids = index.ids
        candidate_vectors = index.vectors
    else:
        eligible = np.isin(index.ids, list(allowed_ids))
        candidate_ids = index.ids[eligible]
        candidate_vectors = index.vectors[eligible]
        if not len(candidate_ids):
            return []

    scores = candidate_vectors @ query
    order = np.argsort(-scores, kind="stable")[:k]
    ids = [int(candidate_ids[position]) for position in order]
    placeholders = ",".join("?" for _ in ids)
    with closing(get_connection()) as connection:
        thumbnail_dimensions = thumbnail_dimensions_sql(connection)
        rows = connection.execute(
            f"""
            SELECT id, title, artist, date, image_url, thumbnail_url,
                   source_page_url, credit_line, source_institution, object_name,
                   medium, dimensions, height, width, department, classification,
                   culture, period, dynasty, reign, country, accession_number,
                   is_public_domain, {thumbnail_dimensions}
            FROM images
            WHERE id IN ({placeholders})
            """,
            ids,
        ).fetchall()
    rows_by_id = {row["id"]: row for row in rows}
    missing = set(ids) - rows_by_id.keys()
    if missing:
        raise RuntimeError("Search index is out of date; restart the application")
    return [
        _match_from_row(rows_by_id[image_id], float(scores[position]))
        for image_id, position in zip(ids, order)
    ]


def _match_from_row(row: Row, score: float) -> SearchMatch:
    return SearchMatch(
        id=row["id"],
        title=row["title"],
        artist=row["artist"],
        date=row["date"],
        image_url=row["image_url"],
        thumbnail_url=row["thumbnail_url"] or row["image_url"],
        thumbnail_width=row["thumbnail_width"],
        thumbnail_height=row["thumbnail_height"],
        met_page_url=row["source_page_url"],
        credit_line=row["credit_line"],
        museum=row["source_institution"],
        object_name=row["object_name"],
        medium=row["medium"],
        dimensions=row["dimensions"],
        height=row["height"],
        width=row["width"],
        department=row["department"],
        classification=row["classification"],
        culture=row["culture"],
        period=row["period"],
        dynasty=row["dynasty"],
        reign=row["reign"],
        country=row["country"],
        accession_number=row["accession_number"],
        is_public_domain=(
            bool(row["is_public_domain"])
            if row["is_public_domain"] is not None
            else None
        ),
        score=score,
    )
