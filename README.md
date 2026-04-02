# HN RSS → JSON → Discord

Pulls **Hacker News** stories via **[HNRSS](https://hnrss.org/)**, optionally summarizes each article with **Ollama**, stores everything in **`news.json`**, and serves a Discord bot that responds to **`$menu`** with buttons and short embeds.

## What runs where

| Piece                      | Role                                                                                    |
| -------------------------- | --------------------------------------------------------------------------------------- |
| `news_sync.py`             | One-shot: fetch RSS, merge into `news.json`, optional AI summaries.                     |
| `news_scheduler.py`        | Same sync on a **2-hour** loop (`--once` for a single run).                             |
| `docker-entrypoint.sh`     | Starts the scheduler in the background, then **`discord_runner.py`** in the foreground. |
| `ollama` (Compose service) | Local LLM API; the `news` container calls it at `OLLAMA_URL`.                           |

## Quick start (Docker)

1. Create **`.env`** in this directory with at least **`DISCORD_BOT_TOKEN`** (or **`DISCORD_TOKEN`**). Ensure **`news.json`** exists (repo includes one; or `echo '{"news":[]}' > news.json`).

2. Start stack:

   ```bash
   ./run.sh
   ```

   Or: `docker compose up --build`

3. Pull the default small model once (from host):

   ```bash
   docker compose exec ollama ollama pull qwen2.5:0.5b
   ```

4. In Discord, run **`$menu`** to open the story picker.

## Environment variables

| Variable                                | Meaning                                                                                                                                        |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `DISCORD_BOT_TOKEN` / `DISCORD_TOKEN`   | Discord bot token.                                                                                                                             |
| `OLLAMA_URL`                            | Base URL (e.g. `http://ollama:11434` in Compose). Compose overrides localhost for the `news` service.                                          |
| `OLLAMA_MODEL`                          | Model name (default `qwen2.5:0.5b`).                                                                                                           |
| `HNRSS_FEED_URL` / `HNRSS_URL`          | RSS URL (default `https://hnrss.org/frontpage`). Front page is usually **~20–30** items; use another HNRSS path for more or different stories. |
| `NEWS_USE_OLLAMA`                       | `0` disables summarization (RSS text only).                                                                                                    |
| `NEWS_BACKGROUND_ENRICH`                | `0` waits for all summaries in-process each sync; default uses a background thread after the fast merge.                                       |
| `NEWS_OLLAMA_STREAM`                    | `0` turns off streaming mode for `/api/generate`.                                                                                              |
| `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` | Passed to Ollama to limit RAM use.                                                                                                             |

## `news.json` lifecycle

- Each sync puts **current RSS URLs first** (HN order), then **appends** older rows that are no longer on that feed. Nothing is auto-deleted.
- **`enrichment_ok`** marks AI success; Discord hides rows where it is explicitly `false`.

## Local run (no Docker)

````bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt# HN RSS → JSON → Discord

Pulls **Hacker News** stories via **[HNRSS](https://hnrss.org/)**, optionally summarizes each article with **Ollama**, stores everything in **`news.json`**, and serves a Discord bot that responds to **`$menu`** with buttons and short embeds.

## What runs where

| Piece | Role |
|--------|------|
| `news_sync.py` | One-shot: fetch RSS, merge into `news.json`, optional AI summaries. |
| `news_scheduler.py` | Same sync on a **2-hour** loop (`--once` for a single run). |
| `docker-entrypoint.sh` | Starts the scheduler in the background, then **`discord_runner.py`** in the foreground. |
| `ollama` (Compose service) | Local LLM API; the `news` container calls it at `OLLAMA_URL`. |

## Quick start (Docker)

1. Create **`.env`** in this directory with at least **`DISCORD_BOT_TOKEN`** (or **`DISCORD_TOKEN`**). Ensure **`news.json`** exists (repo includes one; or `echo '{"news":[]}' > news.json`).

2. Start stack:

   ```bash
   ./run.sh
````

Or: `docker compose up --build`

3. Pull the default small model once (from host):

   ```bash
   docker compose exec ollama ollama pull qwen2.5:0.5b
   ```

4. In Discord, run **`$menu`** to open the story picker.

## Environment variables

| Variable                                | Meaning                                                                                                                                        |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `DISCORD_BOT_TOKEN` / `DISCORD_TOKEN`   | Discord bot token.                                                                                                                             |
| `OLLAMA_URL`                            | Base URL (e.g. `http://ollama:11434` in Compose). Compose overrides localhost for the `news` service.                                          |
| `OLLAMA_MODEL`                          | Model name (default `qwen2.5:0.5b`).                                                                                                           |
| `HNRSS_FEED_URL` / `HNRSS_URL`          | RSS URL (default `https://hnrss.org/frontpage`). Front page is usually **~20–30** items; use another HNRSS path for more or different stories. |
| `NEWS_USE_OLLAMA`                       | `0` disables summarization (RSS text only).                                                                                                    |
| `NEWS_BACKGROUND_ENRICH`                | `0` waits for all summaries in-process each sync; default uses a background thread after the fast merge.                                       |
| `NEWS_OLLAMA_STREAM`                    | `0` turns off streaming mode for `/api/generate`.                                                                                              |
| `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` | Passed to Ollama to limit RAM use.                                                                                                             |

## `news.json` lifecycle

- Each sync puts **current RSS URLs first** (HN order), then **appends** older rows that are no longer on that feed. Nothing is auto-deleted.
- **`enrichment_ok`** marks AI success; Discord hides rows where it is explicitly `false`.

## Local run (no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DISCORD_BOT_TOKEN=...
export OLLAMA_URL=http://127.0.0.1:11434   # if using local Ollama
python news_sync.py          # sync once (waits for background enrich to finish)
python news_scheduler.py     # loop every 2 hours
python discord_runner.py     # bot (separate terminal)
```

Use **`python news_sync.py --foreground-enrich`** to summarize in th# HN RSS → JSON → Discord

Pulls **Hacker News** stories via **[HNRSS](https://hnrss.org/)**, optionally summarizes each article with **Ollama**, stores everything in **`news.json`**, and serves a Discord bot that responds to **`$menu`** with buttons and short embeds.

## What runs where

| Piece                      | Role                                                                                    |
| -------------------------- | --------------------------------------------------------------------------------------- |
| `news_sync.py`             | One-shot: fetch RSS, merge into `news.json`, optional AI summaries.                     |
| `news_scheduler.py`        | Same sync on a **2-hour** loop (`--once` for a single run).                             |
| `docker-entrypoint.sh`     | Starts the scheduler in the background, then **`discord_runner.py`** in the foreground. |
| `ollama` (Compose service) | Local LLM API; the `news` container calls it at `OLLAMA_URL`.                           |

## Quick start (Docker)

1. Create **`.env`** in this directory with at least **`DISCORD_BOT_TOKEN`** (or **`DISCORD_TOKEN`**). Ensure **`news.json`** exists (repo includes one; or `echo '{"news":[]}' > news.json`).

2. Start stack:

   ```bash
   ./run.sh
   ```

   Or: `docker compose up --build`

3. Pull the default small model once (from host):

   ```bash
   docker compose exec ollama ollama pull qwen2.5:0.5b
   ```

4. In Discord, run **`$menu`** to open the story picker.

## Environment variables

| Variable                                | Meaning                                                                                                                                        |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `DISCORD_BOT_TOKEN` / `DISCORD_TOKEN`   | Discord bot token.                                                                                                                             |
| `OLLAMA_URL`                            | Base URL (e.g. `http://ollama:11434` in Compose). Compose overrides localhost for the `news` service.                                          |
| `OLLAMA_MODEL`                          | Model name (default `qwen2.5:0.5b`).                                                                                                           |
| `HNRSS_FEED_URL` / `HNRSS_URL`          | RSS URL (default `https://hnrss.org/frontpage`). Front page is usually **~20–30** items; use another HNRSS path for more or different stories. |
| `NEWS_USE_OLLAMA`                       | `0` disables summarization (RSS text only).                                                                                                    |
| `NEWS_BACKGROUND_ENRICH`                | `0` waits for all summaries in-process each sync; default uses a background thread after the fast merge.                                       |
| `NEWS_OLLAMA_STREAM`                    | `0` turns off streaming mode for `/api/generate`.                                                                                              |
| `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` | Passed to Ollama to limit RAM use.                                                                                                             |

## `news.json` lifecycle

- Each sync puts **current RSS URLs first** (HN order), then **appends** older rows that are no longer on that feed. Nothing is auto-deleted.
- **`enrichment_ok`** marks AI success; Discord hides rows where it is explicitly `false`.

## Local run (no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DISCORD_BOT_TOKEN=...
export OLLAMA_URL=http://127.0.0.1:11434   # if using local Ollama
python news_sync.py          # sync once (waits for background enrich to finish)
python news_scheduler.py     # loop every 2 hours
python discord_runner.py     # bot (separate terminal)
```

Use **`python news_sync.py --foreground-enrich`** to summarize in the main thread only.

## Project layout

- `article_enrich.py` — fetch article HTML, Ollama summarize, RSS fallback on 403, Discord body formatting.
- `news_sync.py` — RSS parse, merge, optional enrichment.
- `discord_runner.py` — `$menu` buttons (max **25** per Discord API).

## License

Use and modify for your own setup; no warranty implied.
e main thread only.

## Project layout

- `article_enrich.py` — fetch article HTML, Ollama summarize, RSS fallback on 403, Discord body formatting.
- `news_sync.py` — RSS parse, merge, optional enrichment.
- `discord_runner.py` — `$menu` buttons (max **25** per Discord API).

## License

Use and modify for your own setup; no warranty implied.

export DISCORD_BOT_TOKEN=...
export OLLAMA_URL=http://127.0.0.1:11434 # if using local Ollama
python news_sync.py # sync once (waits for background enrich to finish)
python news_scheduler.py # loop every 2 hours
python discord_runner.py # bot (separate terminal)

```

Use **`python news_sync.py --foreground-enrich`** to summarize in the main thread only.

## Project layout

- `article_enrich.py` — fetch article HTML, Ollama summarize, RSS fallback on 403, Discord body formatting.
- `news_sync.py` — RSS parse, merge, optional enrichment.
- `discord_runner.py` — `$menu` buttons (max **25** per Discord API).

## License

Use and modify for your own setup; no warranty implied.
```
