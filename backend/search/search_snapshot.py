from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import numpy as np

from backend.config import MODEL_NAME, MODEL_REVISION
from backend.search.index import SearchIndex, load_search_index_from_connection
from backend.storage.sqlite import (
    create_medium_category_table,
    thumbnail_dimensions_sql,
    validate_medium_category_table,
)

_METADATA_COLUMNS = (
    "id", "title", "artist", "date", "date_start_year", "date_end_year",
    "image_url", "thumbnail_url",
    "thumbnail_width", "thumbnail_height",
    "source_page_url", "credit_line", "source_institution", "source_category",
    "object_name", "object_type_normalized",
    "medium", "medium_normalized", "dimensions", "height", "width", "department",
    "classification", "culture", "period", "dynasty", "reign", "country",
    "accession_number", "is_public_domain",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_medium_categories(connection: sqlite3.Connection) -> None:
    validate_medium_category_table(connection)
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(image_medium_categories)")
    }
    if not {"image_id", "category"}.issubset(columns):
        raise ValueError(
            "Missing medium categories; migrate the full database and rebuild the snapshot"
        )
    if connection.execute(
        """
        SELECT images.id FROM images
        WHERE NOT EXISTS (
            SELECT 1 FROM image_medium_categories WHERE image_id = images.id
        )
        LIMIT 1
        """
    ).fetchone() is not None:
        raise ValueError(
            "Incomplete medium categories; migrate the full database and rebuild the snapshot"
        )


def create_snapshot(database: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        staging = Path(temporary)
        metadata_path = staging / "metadata.sqlite3"
        index_path = staging / "index.npz"
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            source.row_factory = sqlite3.Row
            source.execute("BEGIN")
            _validate_medium_categories(source)
            indexes = load_search_index_from_connection(source)
            columns = ", ".join(_METADATA_COLUMNS)
            source_columns = ", ".join(
                thumbnail_dimensions_sql(source)
                if column == "thumbnail_width"
                else column
                for column in _METADATA_COLUMNS
                if column != "thumbnail_height"
            )
            definitions = ", ".join(
                f"{column} {'INTEGER PRIMARY KEY' if column == 'id' else 'INTEGER' if column in {'is_public_domain', 'thumbnail_width', 'thumbnail_height', 'date_start_year', 'date_end_year'} else 'TEXT'}"
                for column in _METADATA_COLUMNS
            )
            placeholders = ", ".join("?" for _ in _METADATA_COLUMNS)
            with closing(sqlite3.connect(metadata_path)) as metadata:
                metadata.execute(f"CREATE TABLE images ({definitions})")
                metadata.executemany(
                    f"INSERT INTO images ({columns}) VALUES ({placeholders})",
                    source.execute(f"SELECT {source_columns} FROM images"),
                )
                create_medium_category_table(metadata)
                metadata.executemany(
                    "INSERT INTO image_medium_categories (image_id, category) VALUES (?, ?)",
                    source.execute("SELECT image_id, category FROM image_medium_categories"),
                )
                metadata.commit()

        arrays = {}
        for dimensions, index in indexes.items():
            arrays[f"ids_{dimensions}"] = index.ids
            arrays[f"vectors_{dimensions}"] = index.vectors
        np.savez(index_path, **arrays)
        manifest = {
            "version": 1,
            "model_name": MODEL_NAME,
            "model_revision": MODEL_REVISION,
            "dimensions": sorted(indexes),
            "metadata_sha256": _sha256(metadata_path),
            "index_sha256": _sha256(index_path),
        }
        (staging / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        for name in ("metadata.sqlite3", "index.npz", "manifest.json"):
            os.replace(staging / name, output / name)
    print(f"Search snapshot created in {output}", flush=True)


def check_model_matches_snapshot(directory: Path, encoder_manifest: dict) -> None:
    """Refuse to serve when the encoder and the stored matrix come from different models."""
    snapshot = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    for key in ("model_name", "model_revision"):
        if snapshot[key] != encoder_manifest[key]:
            raise RuntimeError(
                f"ONNX model {key} {encoder_manifest[key]!r} does not match search "
                f"snapshot {key} {snapshot[key]!r}; regenerate one of them."
            )


def load_snapshot(directory: Path) -> dict[int, SearchIndex]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest["version"] != 1
        or manifest["model_name"] != MODEL_NAME
        or manifest["model_revision"] != MODEL_REVISION
    ):
        raise ValueError("Search snapshot format or CLIP model does not match configuration")
    for name, key in (("metadata.sqlite3", "metadata_sha256"), ("index.npz", "index_sha256")):
        if _sha256(directory / name) != manifest[key]:
            raise ValueError(f"Search snapshot checksum mismatch: {name}")

    metadata_uri = (directory / "metadata.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(metadata_uri, uri=True)) as metadata:
        _validate_medium_categories(metadata)

    indexes = {}
    with np.load(directory / "index.npz", allow_pickle=False) as arrays:
        for dimensions in manifest["dimensions"]:
            if not isinstance(dimensions, int) or dimensions < 1 or dimensions in indexes:
                raise ValueError("Invalid search snapshot dimensions")
            ids = arrays[f"ids_{dimensions}"]
            vectors = arrays[f"vectors_{dimensions}"]
            if (
                ids.dtype != np.int64
                or vectors.dtype != np.float32
                or ids.ndim != 1
                or not len(ids)
                or vectors.shape != (len(ids), dimensions)
                or not np.isfinite(vectors).all()
            ):
                raise ValueError("Invalid search snapshot arrays")
            indexes[dimensions] = SearchIndex(ids=ids, vectors=vectors)
    return indexes
