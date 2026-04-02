"""Fetch article HTML and summarize with Ollama (shared by news_sync and main)."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

FETCH_TIMEOUT = 25.0
OLLAMA_TIMEOUT = 180.0
# Keep article extract bounded so smaller GPUs / default num_ctx don’t OOM (Ollama often returns 500).
MAX_INPUT_CHARS = 4_000
OLLAMA_RETRIES = 3
OLLAMA_RETRY_DELAY = 2.0

# Many publishers block non-browser clients; some still block datacenter IPs (then we fall back to RSS text).
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _env_unquote(value: str) -> str:
    """Strip whitespace and wrapping quotes from env vars (e.g. OLLAMA_URL=\"http://...\")."""
    v = value.strip()
    while True:
        next_v = v.strip('"').strip("'").strip()
        if next_v == v:
            return next_v
        v = next_v


# HNRSS plain-text descriptions include "Comments URL: https://news.ycombinator.com/item?..."
_HNRSS_COMMENTS_RE = re.compile(
    r"\s*Comments URL:\s*https?://(?:www\.)?news\.ycombinator\.com/\S+",
    re.IGNORECASE,
)


def strip_hnrss_comments_metadata(text: str) -> str:
    """Remove Hacker News discussion link line copied from hnrss descriptions."""
    if not isinstance(text, str) or not text:
        return text if isinstance(text, str) else ""
    cleaned = _HNRSS_COMMENTS_RE.sub(" ", text)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


_ARTICLE_URL_LINE_RE = re.compile(r"\s*Article URL:\s*https?://\S+", re.IGNORECASE)
_POINTS_RE = re.compile(r"\s*Points:\s*\d+\s*", re.IGNORECASE)
_HASH_COMMENTS_RE = re.compile(r"\s*#\s*Comments:\s*\d+\s*", re.IGNORECASE)

# Appended to AI summary in news.json; Discord shows the full block with spacing + link label.
CONTENT_FOOTER_LABEL = "Original article (blog page):"


def discord_news_body(raw: str) -> str:
    """Body text for Discord: formatted summary + link line when enriched; else cleaned RSS."""
    if not isinstance(raw, str):
        raw = ""
    text = raw.strip()
    marker_new = f"\n\n{CONTENT_FOOTER_LABEL}\n"
    if marker_new in text:
        return text[:4096]
    if "\n\nArticle:" in text:
        summary, _, rest = text.partition("\n\nArticle:")
        u = rest.strip()
        return f"{summary.strip()}\n\n{CONTENT_FOOTER_LABEL}\n{u}"[:4096]
    cleaned = strip_hnrss_comments_metadata(text)
    cleaned = _ARTICLE_URL_LINE_RE.sub(" ", cleaned)
    cleaned = _POINTS_RE.sub(" ", cleaned)
    cleaned = _HASH_COMMENTS_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if cleaned:
        return cleaned[:4096]
    return (
        "No summary yet. Set **OLLAMA_URL** and run **`python news_sync.py`** so entries get "
        "AI summaries (otherwise only feed metadata is stored)."
    )


def resolve_ollama_generate_url() -> str | None:
    raw = _env_unquote(os.getenv("OLLAMA_URL") or "")
    if not raw:
        return None
    base = raw.rstrip("/")
    if base.endswith("/api/generate"):
        return base
    return f"{base}/api/generate"


def ollama_model() -> str:
    # Default ~0.5B — fits ~1 GiB Ollama; llama3.2:1b needs ~1.5 GiB. Raise Docker memory or pick a bigger model if you have RAM.
    return _env_unquote(os.getenv("OLLAMA_MODEL") or "qwen2.5:0.5b") or "qwen2.5:0.5b"


def _parse_positive_int(name: str, default: int) -> int:
    try:
        v = int((os.getenv(name) or str(default)).strip())
        return v if v > 0 else default
    except ValueError:
        return default


def ollama_request_options() -> dict:
    """Tunable via OLLAMA_NUM_CTX / OLLAMA_NUM_PREDICT to reduce RAM use and 500 errors."""
    return {
        "num_ctx": _parse_positive_int("OLLAMA_NUM_CTX", 2048),
        "num_predict": _parse_positive_int("OLLAMA_NUM_PREDICT", 512),
    }


def _ollama_error_detail(response: requests.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict) and data.get("error"):
            return str(data["error"])
    except ValueError:
        pass
    return (response.text or "(empty body)")[:500]


def ai_enrichment_enabled() -> bool:
    if resolve_ollama_generate_url() is None:
        return False
    flag = (os.getenv("NEWS_USE_OLLAMA") or "1").strip().lower()
    return flag not in ("0", "false", "no", "off")


def ollama_streaming_enabled() -> bool:
    """Use Ollama's streaming generate API (line-delimited JSON); disable with NEWS_OLLAMA_STREAM=0."""
    flag = (os.getenv("NEWS_OLLAMA_STREAM") or "1").strip().lower()
    return flag not in ("0", "false", "no", "off")


def _parse_ollama_stream(response: requests.Response) -> str:
    parts: list[str] = []
    for line in response.iter_lines(decode_unicode=True):
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        chunk = obj.get("response")
        if chunk:
            parts.append(chunk)
        if obj.get("done"):
            break
    return "".join(parts).strip()


def extract_article_text(url: str, timeout: float = FETCH_TIMEOUT) -> str:
    response = requests.get(
        url,
        timeout=timeout,
        headers=_BROWSER_HEADERS,
        allow_redirects=True,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    parts = [p.get_text(separator=" ", strip=True) for p in soup.find_all("p")]
    body = " ".join(p for p in parts if p)
    block = f"TITLE: {title}\nCONTENT: {body}"
    return block[:MAX_INPUT_CHARS]


def summarize_with_ollama(article_text: str, generate_url: str, model: str) -> str:
    prompt = (
        "Summarize the following for a general reader. Keep it simple and scannable:\n"
        "• 3–5 short paragraphs (each 1–2 sentences), OR one tight block with a blank line "
        "between ideas.\n"
        "• Under ~120 words unless essential facts need a little more—no fluff.\n"
        "• Cover what happened, who it involves, and why it matters. No title line, no bullets, "
        "no numbered lists, no markdown headings, no 'This article' opener.\n"
        "• If the input is empty or useless, reply in one short sentence saying so.\n\n"
        f"{article_text}"
    )
    options = ollama_request_options()
    use_stream = ollama_streaming_enabled()
    last_detail = ""
    for attempt in range(OLLAMA_RETRIES):
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": use_stream,
            "options": options,
        }
        try:
            response = requests.post(
                generate_url,
                json=payload,
                timeout=OLLAMA_TIMEOUT,
                stream=use_stream,
            )
        except requests.RequestException as exc:
            last_detail = str(exc)
            if attempt + 1 < OLLAMA_RETRIES:
                time.sleep(OLLAMA_RETRY_DELAY * (attempt + 1))
                continue
            raise RuntimeError(f"Ollama request failed: {last_detail}") from exc

        if response.ok:
            if use_stream:
                out = _parse_ollama_stream(response)
                if not out and attempt + 1 < OLLAMA_RETRIES:
                    logger.warning("Ollama stream returned empty — retrying non-streaming")
                    use_stream = False
                    continue
                return out
            try:
                body = response.json()
            except ValueError as exc:
                raise RuntimeError(f"Ollama returned invalid JSON: {response.text[:300]}") from exc
            return (body.get("response") or "").strip()

        last_detail = _ollama_error_detail(response)
        if response.status_code in (500, 502, 503, 429) and attempt + 1 < OLLAMA_RETRIES:
            logger.warning(
                "Ollama HTTP %s (try %s/%s): %s — retrying in %.1fs",
                response.status_code,
                attempt + 1,
                OLLAMA_RETRIES,
                last_detail,
                OLLAMA_RETRY_DELAY * (attempt + 1),
            )
            time.sleep(OLLAMA_RETRY_DELAY * (attempt + 1))
            continue
        break
    raise RuntimeError(f"Ollama HTTP {response.status_code}: {last_detail}")


def _rss_fallback_article_text(item: dict) -> str | None:
    """Build prompt text from RSS fields when the live page is blocked."""
    rss = strip_hnrss_comments_metadata((item.get("content") or ""))
    if not rss.strip():
        return None
    title = (item.get("title") or "").strip()
    block = (
        f"TITLE: {title}\n"
        "NOTE: The article page could not be fetched (e.g. paywall or bot block). "
        "Write a concise summary using ONLY the RSS/feed excerpt below — do not invent facts.\n"
        f"FEED EXCERPT:\n{rss}"
    )
    return block[:MAX_INPUT_CHARS]


def enrich_item_content(item: dict, generate_url: str, model: str) -> dict:
    """Replace content with AI summary on success; keep RSS snippet on failure."""
    url = item.get("url")
    if not isinstance(url, str) or not url:
        return item
    try:
        try:
            article_text = extract_article_text(url)
        except requests.HTTPError as http_err:
            resp = getattr(http_err, "response", None)
            code = resp.status_code if resp is not None else 0
            if code in (401, 403, 429, 451):
                fb = _rss_fallback_article_text(item)
                if fb is None:
                    raise
                logger.info(
                    "Article fetch HTTP %s for %s — summarizing RSS excerpt with Ollama",
                    code,
                    url,
                )
                article_text = fb
            else:
                raise
        summary = strip_hnrss_comments_metadata(summarize_with_ollama(article_text, generate_url, model))
        if summary:
            merged = dict(item)
            merged["content"] = (
                f"{summary.strip()}\n\n{CONTENT_FOOTER_LABEL}\n{url}"
            )
            merged["enrichment_ok"] = True
            return merged
    except Exception as exc:
        logger.warning("AI enrichment failed for %s: %s — keeping RSS snippet", url, exc)
        merged = dict(item)
        c = merged.get("content")
        if isinstance(c, str):
            merged["content"] = strip_hnrss_comments_metadata(c)
        merged["enrichment_ok"] = False
        return merged
    out = dict(item)
    raw = out.get("content")
    if isinstance(raw, str):
        out["content"] = strip_hnrss_comments_metadata(raw)
    out["enrichment_ok"] = False
    return out


def load_dotenv_if_present() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.is_file():
        load_dotenv(env_path)
