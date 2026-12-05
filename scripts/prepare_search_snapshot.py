import argparse
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    from backend.config import SQLITE_DB_PATH
    from backend.search.search_snapshot import create_snapshot

    parser = argparse.ArgumentParser(
        description="Build a matching search matrix and metadata snapshot for deployment."
    )
    parser.add_argument("--database", type=Path, default=SQLITE_DB_PATH)
    parser.add_argument("--output", type=Path, default=Path("search_snapshot"))
    args = parser.parse_args()
    create_snapshot(args.database, args.output)


if __name__ == "__main__":
    main()
