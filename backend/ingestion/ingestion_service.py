from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace

import requests
from PIL import ImageOps

from backend.config import MODEL_NAME, MODEL_REVISION
from backend.encoders.torch_encoder import get_image_embedding
from backend.ingestion.downloader import download_image
from backend.ingestion.models import ScrapedImage
from backend.storage.sqlite import existing_embedding_urls
from backend.storage.storage_service import save_image_record_embedding

ProgressCallback = Callable[[int, int, int], None]
PROGRESS_INTERVAL_SECONDS = 60.0


def process_images(
    images: Sequence[ScrapedImage],
    delay_seconds: float,
    progress_callback: ProgressCallback | None = None,
    progress_offset: int = 0,
    progress_total: int | None = None,
) -> int:
    known_urls = existing_embedding_urls(
        [image.image_url for image in images],
        model_name=MODEL_NAME,
        model_revision=MODEL_REVISION,
    )
    pending: list[ScrapedImage] = []
    queued_urls: set[str] = set()
    for image in images:
        if image.image_url not in known_urls and image.image_url not in queued_urls:
            pending.append(image)
            queued_urls.add(image.image_url)
    if not pending:
        return 0

    from backend.bootstrap import load_clip_model

    model, processor = load_clip_model()
    saved_count = 0
    last_progress_at = time.monotonic()
    absolute_total = progress_total or progress_offset + len(pending)
    for index, image in enumerate(pending):
        absolute_processed = progress_offset + index + 1
        print(
            f"Processing image {absolute_processed}/{absolute_total}: "
            f"{image.image_url}",
            flush=True,
        )
        try:
            downloaded_image = download_image(image.image_url)
            if not image.thumbnail_url or image.thumbnail_url == image.image_url:
                width, height = ImageOps.exif_transpose(downloaded_image).size
                image = replace(image, thumbnail_width=width, thumbnail_height=height)
            embedding = get_image_embedding(model, processor, downloaded_image)
            saved = save_image_record_embedding(image, embedding[0].tolist())
            if saved:
                saved_count += 1
                if saved_count % 100 == 0:
                    print(
                        f"Saved {saved_count} image embeddings so far.",
                        flush=True,
                    )
        except (OSError, ValueError, requests.RequestException) as error:
            print(f"Skipping {image.image_url}: {error}", flush=True)
        finally:
            processed_count = index + 1
            now = time.monotonic()
            if progress_callback and (
                now - last_progress_at >= PROGRESS_INTERVAL_SECONDS
                or processed_count == len(pending)
            ):
                progress_callback(
                    progress_offset + processed_count,
                    absolute_total,
                    saved_count,
                )
                last_progress_at = now
            if index < len(pending) - 1:
                time.sleep(delay_seconds)
    return saved_count
