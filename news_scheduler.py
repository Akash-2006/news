"""Standalone scheduler: sync HNRSS into news.json every 2 hours, or --once."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from news_sync import default_news_json_path, run_sync_once, wait_for_enrichment_if_any

INTERVAL_SECONDS = 2 * 60 * 60


def main() -> None:
    parser = argparse.ArgumentParser(description="Periodic HNRSS sync into news.json")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single sync and exit",
    )
    parser.add_argument(
        "--news-json",
        type=Path,
        default=None,
        help="Path to news.json (default: beside news_sync.py)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    path = (args.news_json or default_news_json_path()).resolve()

    if args.once:
        try:
            run_sync_once(path)
        except Exception as exc:
            logging.error("Sync failed: %s", exc)
            sys.exit(1)
        finally:
            wait_for_enrichment_if_any()
        return

    while True:
        try:
            run_sync_once(path)
            logging.info("Next sync in %s seconds", INTERVAL_SECONDS)
        except Exception as exc:
            logging.error("Sync failed: %s", exc)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
