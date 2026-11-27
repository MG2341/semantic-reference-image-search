import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

MODEL_NAME = os.getenv("CLIP_MODEL_NAME", "openai/clip-vit-base-patch32")
MODEL_REVISION = os.getenv("CLIP_MODEL_REVISION", "main")
SEARCH_SNAPSHOT_DIR = os.getenv("SEARCH_SNAPSHOT_DIR")
ENCODER = os.getenv("ENCODER", "torch").strip().lower()
ONNX_MODEL_DIR = Path(os.getenv("ONNX_MODEL_DIR", "onnx_model"))
QUERY_CACHE_SIZE = int(os.getenv("QUERY_CACHE_SIZE", "256"))
SQLITE_DB_PATH = (
    Path(SEARCH_SNAPSHOT_DIR) / "metadata.sqlite3"
    if SEARCH_SNAPSHOT_DIR
    else Path(os.getenv("SQLITE_DB_PATH", "data/reference_images.db"))
)
GCS_DATABASE_BUCKET = os.getenv("GCS_DATABASE_BUCKET")
GCS_DATABASE_OBJECT = os.getenv("GCS_DATABASE_OBJECT")
