from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import DATABASE_PATH
from src.init_db import init_db


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap demo database data.")
    parser.add_argument("--db-path", default=str(DATABASE_PATH))
    parser.add_argument("--force", action="store_true", help="Recreate the demo database even if it already exists.")
    parser.add_argument("--if-missing", action="store_true", help="Only create the database if it does not exist.")
    args = parser.parse_args()

    db_path = Path(args.db_path)
    if args.if_missing and db_path.exists():
        print(f"Demo database already exists at {db_path}")
        return 0

    if db_path.exists() and not args.force and not args.if_missing:
        print(f"Database already exists at {db_path}. Use --force to recreate it.")
        return 0

    init_db(str(db_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
