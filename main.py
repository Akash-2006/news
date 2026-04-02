"""Example: fetch one article and summarize with Ollama (same pipeline as news_sync)."""

from __future__ import annotations

import os
import sys

from article_enrich import (
    CONTENT_FOOTER_LABEL,
    extract_article_text,
    load_dotenv_if_present,
    ollama_model,
    resolve_ollama_generate_url,
    strip_hnrss_comments_metadata,
    summarize_with_ollama,
)

DEFAULT_URL = (
    "https://home.cern/news/news/engineering/cern-levels-new-superconducting-karts"
)


def main() -> None:
    load_dotenv_if_present()
    url = (os.getenv("ARTICLE_URL") or DEFAULT_URL).strip()
    generate_url = resolve_ollama_generate_url()
    if not generate_url:
        print(
            "Set OLLAMA_URL (e.g. http://localhost:11434) for Ollama.",
            file=sys.stderr,
        )
        sys.exit(1)
    model = ollama_model()
    clean = extract_article_text(url)
    summary = strip_hnrss_comments_metadata(
        summarize_with_ollama(clean, generate_url, model)
    ).strip()
    print(f"{summary}\n\n{CONTENT_FOOTER_LABEL}\n{url}")


if __name__ == "__main__":
    main()
