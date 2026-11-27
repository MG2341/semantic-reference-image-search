import argparse
from pathlib import Path

from app.config import SQLITE_DB_PATH
from app.search_snapshot import create_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a matching search matrix and metadata snapshot for deployment."
    )
    parser.add_argument("--database", type=Path, default=SQLITE_DB_PATH)
    parser.add_argument("--output", type=Path, default=Path("search_snapshot"))
    args = parser.parse_args()
    create_snapshot(args.database, args.output)


if __name__ == "__main__":
    main()
