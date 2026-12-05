from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.bootstrap import initialize_database  # noqa: E402
from backend.ingestion.ingestion_service import process_images  # noqa: E402
from backend.ingestion.whitney import discover_whitney_images, parse_whitney_page  # noqa: E402
from backend.storage.sqlite import get_scrape_progress, set_scrape_progress  # noqa: E402

WHITNEY_PROGRESS_SOURCE = "whitney-all-pages"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch artwork images from the Whitney Museum API."
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Walk the full Whitney artwork listing",
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=20,
        help="Maximum images for a small run (default: 20)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        help="Maximum Whitney API pages to scan",
    )
    parser.add_argument(
        "--start-page",
        type=int,
        default=1,
        help="Starting Whitney API page (default: 1)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue --all scraping from persisted Whitney page progress",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds between image downloads (default: 1)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover and print records without downloading or storing images",
    )
    args = parser.parse_args()

    if args.max_images < 1:
        parser.error("--max-images must be at least 1")
    if args.max_pages is not None and args.max_pages < 1:
        parser.error("--max-pages must be at least 1")
    if args.start_page < 1:
        parser.error("--start-page must be at least 1")
    if args.delay < 0:
        parser.error("--delay cannot be negative")
    if args.resume and not args.all:
        parser.error("--resume requires --all")
    if args.resume and args.start_page != 1:
        parser.error("--resume and --start-page cannot be used together")

    initialize_database()
    start_page = (
        max(1, get_scrape_progress(WHITNEY_PROGRESS_SOURCE))
        if args.resume
        else args.start_page
    )
    discovery = discover_whitney_images(
        max_images=None if args.all else args.max_images,
        all_records=args.all,
        start_page=start_page,
        max_pages=args.max_pages,
    )
    images = discovery.images
    print(
        f"Discovered {len(images)} Whitney image records across "
        f"{discovery.pages_fetched} pages.",
        flush=True,
    )

    if args.dry_run:
        for index, image in enumerate(images, start=1):
            print(
                f"{index}. {image.title or 'Untitled'} | "
                f"{image.image_url} | {image.source_page_url}"
            )
        print("Dry run complete; no embeddings were downloaded or stored.")
        return

    saved_count = process_images(images, args.delay)
    if args.all:
        next_page = parse_whitney_page(discovery.next_page_url)
        if next_page is not None:
            set_scrape_progress(WHITNEY_PROGRESS_SOURCE, next_page)
        elif discovery.pages_fetched > 0:
            set_scrape_progress(
                WHITNEY_PROGRESS_SOURCE,
                start_page + discovery.pages_fetched,
            )
    print(f"Saved {saved_count} image embeddings.", flush=True)


if __name__ == "__main__":
    main()
