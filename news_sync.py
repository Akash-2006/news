"""Fetch HNRSS front-page RSS and merge items into news.json."""

from __future__ import annotations

import argparse
import errno
import json
import logging
import os
import sys
import threading
import time
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from article_enrich import (
    ai_enrichment_enabled,
    enrich_item_content,
    load_dotenv_if_present,
    ollama_model,
    resolve_ollama_generate_url,
    strip_hnrss_comments_metadata,
)

# HN “front page” in RSS is a short list (~20–30 items)—that’s the feed, not a code cap.
DEFAULT_HNRSS_URL = "https://hnrss.org/frontpage"
DEFAULT_CATEGORY = "HN"


def _hnrss_url() -> str:
    load_dotenv_if_present()
    u = (os.getenv("HNRSS_FEED_URL") or os.getenv("HNRSS_URL") or DEFAULT_HNRSS_URL).strip()
    return u or DEFAULT_HNRSS_URL

logger = logging.getLogger(__name__)

_enrich_thread: threading.Thread | None = None
_enrich_thread_lock = threading.Lock()


def wait_for_enrichment_if_any() -> None:
    """Block until a background enrichment thread finishes (no-op if none or already done)."""
    global _enrich_thread
    with _enrich_thread_lock:
        t = _enrich_thread
    if t is not None and t.is_alive():
        logger.info("Waiting for background enrichment to finish…")
        t.join()


def _truthy_env(name: str, *, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def default_news_json_path() -> Path:
    return Path(__file__).resolve().parent / "news.json"


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or ""
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def _strip_description_to_text(description_html: str) -> str:
    soup = BeautifulSoup(description_html or "", "html.parser")
    return soup.get_text(separator=" ", strip=True)


def fetch_rss_items(timeout: float = 30.0) -> list[dict]:
    feed_url = _hnrss_url()
    response = requests.get(feed_url, timeout=timeout)
    response.raise_for_status()

    try:
        root = ET.fromstring(response.content)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid RSS XML: {exc}") from exc

    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS has no channel element")

    items: list[dict] = []
    for item in channel.findall("item"):
        title_el = item.find("title")
        title = (title_el.text or "").strip() if title_el is not None and title_el.text else ""
        link_el = item.find("link")
        link = (link_el.text or "").strip() if link_el is not None and link_el.text else ""
        desc_el = item.find("description")
        raw_desc = desc_el.text if desc_el is not None and desc_el.text else ""

        if not title or not link:
            continue

        nurl = normalize_url(link)
        if not nurl:
            continue

        items.append(
            {
                "title": title,
                "url": nurl,
                "content": strip_hnrss_comments_metadata(_strip_description_to_text(raw_desc)),
                "category": DEFAULT_CATEGORY,
            }
        )

    logger.info("RSS returned %s stories from %s", len(items), feed_url)
    return items


def _feed_items_with_preserved_enrichment(path: Path, feed_items: list[dict]) -> list[dict]:
    """Reuse last AI summary per URL when still on the front page so the fast merge doesn’t flash to RSS."""
    path = path.resolve()
    if not path.is_file():
        return [dict(x) for x in feed_items]
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return [dict(x) for x in feed_items]
    by_url: dict[str, dict] = {}
    for r in data.get("news") or []:
        if not isinstance(r, dict):
            continue
        u = r.get("url")
        if not isinstance(u, str):
            continue
        key = normalize_url(u)
        if key and key not in by_url:
            by_url[key] = r
    out: list[dict] = []
    for it in feed_items:
        row = dict(it)
        key = normalize_url(row.get("url", ""))
        old = by_url.get(key) if key else None
        if (
            old
            and old.get("enrichment_ok") is True
            and isinstance(old.get("content"), str)
            and (old.get("content") or "").strip()
        ):
            row["content"] = old["content"]
            row["enrichment_ok"] = True
        out.append(row)
    return out


def merge_into_news_json(path: Path, feed_items: list[dict]) -> None:
    path = path.resolve()
    if path.exists():
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        existing_rows = list(data.get("news") or [])
    else:
        existing_rows = []

    id_vals = [r["id"] for r in existing_rows if isinstance(r.get("id"), int)]
    max_id = max(id_vals) if id_vals else 0

    existing_by_url: dict[str, dict] = {}
    for row in existing_rows:
        u = row.get("url")
        if not isinstance(u, str):
            continue
        key = normalize_url(u)
        if not key:
            continue
        if key not in existing_by_url:
            existing_by_url[key] = dict(row)

    feed_urls = {normalize_url(it["url"]) for it in feed_items}

    def _feed_row(oid: int, it: dict) -> dict:
        row = {
            "id": oid,
            "title": it["title"],
            "category": it["category"],
            "content": it["content"],
            "url": it["url"],
        }
        if "enrichment_ok" in it:
            row["enrichment_ok"] = it["enrichment_ok"]
        return row

    merged_feed: list[dict] = []
    for it in feed_items:
        key = normalize_url(it["url"])
        if key in existing_by_url:
            old = existing_by_url[key]
            oid = old.get("id")
            if not isinstance(oid, int):
                max_id += 1
                oid = max_id
            else:
                max_id = max(max_id, oid)
            merged_feed.append(_feed_row(oid, it))
        else:
            max_id += 1
            merged_feed.append(_feed_row(max_id, it))

    leftovers: list[dict] = []
    seen_left = set()
    for row in existing_rows:
        u = row.get("url")
        if not isinstance(u, str):
            continue
        key = normalize_url(u)
        if key in feed_urls or key in seen_left:
            continue
        seen_left.add(key)
        leftovers.append(dict(row))

    if leftovers:
        logger.info(
            "Keeping %s older stor%s not in this RSS pull (appended after current feed)",
            len(leftovers),
            "y" if len(leftovers) == 1 else "ies",
        )

    out = {"news": merged_feed + leftovers}

    fd, tmp_name = tempfile.mkstemp(prefix="news.", suffix=".json", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            json.dump(out, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    try:
        os.replace(tmp_name, path)
    except OSError as exc:
        # Bind-mounting a single file (e.g. Docker Desktop: -v ./news.json:/app/news.json)
        # often makes atomic replace() fail with EBUSY; overwrite in place instead.
        if getattr(exc, "errno", None) != errno.EBUSY:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        try:
            with path.open("w", encoding="utf-8") as final:
                json.dump(out, final, indent=2, ensure_ascii=False)
                final.flush()
                os.fsync(final.fileno())
        finally:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def run_sync_once(news_json_path: Path | None = None, *, background_enrich: bool | None = None) -> None:
    """Fetch RSS, merge into news.json, optionally summarize with Ollama.

    When AI is on and NEWS_BACKGROUND_ENRICH is true (default), ``news.json`` is updated
    immediately with the current feed (previous summaries reused per URL when available),
    then each article is re-summarized in a daemon thread and the file is rewritten after each.

    Every scheduled run: URLs in the latest RSS replace the front section in file order;
    any URLs no longer on the feed stay in ``news`` after that block (not deleted).
    """
    global _enrich_thread
    load_dotenv_if_present()
    if background_enrich is None:
        background_enrich = _truthy_env("NEWS_BACKGROUND_ENRICH", default=True)

    target = (news_json_path or default_news_json_path()).resolve()

    with _enrich_thread_lock:
        if _enrich_thread is not None:
            if _enrich_thread.is_alive():
                logger.info("Previous enrichment still running; waiting before new sync…")
                _enrich_thread.join()
            _enrich_thread = None

    feed_items = fetch_rss_items()
    ollama_url = resolve_ollama_generate_url()
    use_ai = bool(ollama_url and ai_enrichment_enabled())
    items_for_file = _feed_items_with_preserved_enrichment(target, feed_items)

    if use_ai and background_enrich:
        model = ollama_model()
        merge_into_news_json(target, items_for_file)
        logger.info(
            "RSS merged; AI summarization in background (%s, model=%s) — %s items",
            ollama_url,
            model,
            len(items_for_file),
        )
        working = [dict(x) for x in items_for_file]
        snapshot = [dict(x) for x in working]

        def run_enrichment() -> None:
            global _enrich_thread
            try:
                for i, it in enumerate(snapshot):
                    logger.info("Enriching %s/%s …", i + 1, len(snapshot))
                    working[i] = enrich_item_content(it, ollama_url, model)
                    merge_into_news_json(target, list(working))
                    if i + 1 < len(snapshot):
                        time.sleep(0.35)
                logger.info("Background enrichment finished (%s items)", len(snapshot))
            except Exception as exc:
                logger.error("Background enrichment failed: %s", exc)
            finally:
                with _enrich_thread_lock:
                    if _enrich_thread is threading.current_thread():
                        _enrich_thread = None

        # Daemon: periodic scheduler exit (SIGINT) won’t hang on us; one-shot callers should
        # `wait_for_enrichment_if_any()` so work completes before process exit.
        t = threading.Thread(target=run_enrichment, name="news-enrich", daemon=True)
        with _enrich_thread_lock:
            _enrich_thread = t
        t.start()
        return

    if use_ai:
        model = ollama_model()
        logger.info("AI summarization (foreground) (%s, model=%s)", ollama_url, model)
        enriched: list[dict] = []
        for i, it in enumerate(items_for_file):
            logger.info("Enriching %s/%s …", i + 1, len(items_for_file))
            enriched.append(enrich_item_content(it, ollama_url, model))
            if i + 1 < len(items_for_file):
                time.sleep(0.35)
        items_for_file = enriched
    elif not ollama_url:
        logger.info("OLLAMA_URL not set — skipping AI (RSS snippets only)")

    merge_into_news_json(target, items_for_file)
    logger.info("Wrote merged feed (%s feed items) -> %s", len(items_for_file), target)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch HNRSS and merge into news.json (one shot).")
    parser.add_argument(
        "--news-json",
        type=Path,
        default=None,
        help="Path to news.json (default: news.json beside this module)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Same as default; explicit flag for scripts.",
    )
    parser.add_argument(
        "--foreground-enrich",
        action="store_true",
        help="Wait for every Ollama summary before exit (disables background enrichment for this run).",
    )
    args = parser.parse_args()
    _ = args.once

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    path = args.news_json or default_news_json_path()
    try:
        run_sync_once(path, background_enrich=not args.foreground_enrich)
    except Exception as exc:
        logger.error("Sync failed: %s", exc)
        sys.exit(1)
    finally:
        wait_for_enrichment_if_any()


if __name__ == "__main__":
    main()
