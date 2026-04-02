#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

IMAGE_NAME="${IMAGE_NAME:-news-local}"
COMPOSE_FILE="$ROOT/docker-compose.yml"

if [[ ! -f .env ]]; then
  echo "Missing .env in $ROOT — create it with your Discord token (e.g. Token=...)." >&2
  exit 1
fi

if [[ ! -f news.json ]]; then
  echo '{"news":[]}' > news.json
fi

# Read KEY=value from .env (optional export), strip quotes. Fallback if missing.
extract_env() {
  local key="$1" default="$2" line val
  line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?${key}=" .env 2>/dev/null | grep -v '^[[:space:]]*#' || true)"
  line="$(echo "$line" | tail -1)"
  [[ -z "$line" ]] && { echo "$default"; return; }
  val="${line#*=}"
  val="${val%%#*}"
  val="${val%$'\r'}"
  val="${val#\"}"
  val="${val%\"}"
  val="${val#\'}"
  val="${val%\'}"
  val="$(echo "$val" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  [[ -z "$val" ]] && echo "$default" || echo "$val"
}

# Docker Compose V2 plugin (`docker compose`) or legacy (`docker-compose`).
have_docker_compose() {
  docker compose version >/dev/null 2>&1 || docker-compose version >/dev/null 2>&1
}

docker_compose() {
  if docker compose version >/dev/null 2>&1; then
    docker compose "$@"
  else
    docker-compose "$@"
  fi
}

wait_for_ollama() {
  local i
  echo "Waiting for Ollama to accept requests…"
  for i in $(seq 1 120); do
    if docker_compose -f "$COMPOSE_FILE" exec -T ollama ollama list >/dev/null 2>&1; then
      echo "Ollama is ready."
      return 0
    fi
    sleep 1
  done
  echo "Ollama did not become ready in time." >&2
  return 1
}

# Prefer Compose: Ollama service + news app, with automatic model pull.
if have_docker_compose; then
  OLLAMA_MODEL="$(extract_env OLLAMA_MODEL qwen2.5:0.5b)"

  echo "=== 1/4 Starting Ollama container ==="
  docker_compose -f "$COMPOSE_FILE" up -d ollama

  wait_for_ollama

  echo "=== 2/4 Pulling model '$OLLAMA_MODEL' (fast if already downloaded) ==="
  docker_compose -f "$COMPOSE_FILE" exec -T ollama ollama pull "$OLLAMA_MODEL"

  echo "=== 3/4 Building news image (if needed) ==="
  docker_compose -f "$COMPOSE_FILE" build news

  echo "=== 4/4 Starting news (Discord bot + RSS scheduler; Ctrl+C stops news, Ollama keeps running in background) ==="
  docker_compose -f "$COMPOSE_FILE" up news "$@"
  exit $?
fi

echo "docker compose / docker-compose not found — install Compose, or use Docker Desktop." >&2

tmp_env="$(mktemp "${TMPDIR:-/tmp}/news-docker-env.XXXXXX")"
cleanup_env() { rm -f "$tmp_env"; }
trap cleanup_env EXIT

grep -v '^[[:space:]]*#' .env | sed '/^[[:space:]]*$/d' | sed 's/^[[:space:]]*export[[:space:]]\{1,\}//' > "$tmp_env"

docker build -t "$IMAGE_NAME" .

# Inside a lone container, localhost is NOT the host — use host.docker.internal when .env still says localhost.
OLLAMA_HOST_OVERRIDE=()
OLLAMA_RAW="$(extract_env OLLAMA_URL '')"
if [[ -z "$OLLAMA_RAW" || "$OLLAMA_RAW" == *localhost* || "$OLLAMA_RAW" == *127.0.0.1* ]]; then
  OLLAMA_HOST_OVERRIDE=(-e "OLLAMA_URL=http://host.docker.internal:11434")
  echo "Using OLLAMA_URL=http://host.docker.internal:11434 for this container (Ollama on your Mac/host)." >&2
fi

exec docker run --rm -it \
  --add-host=host.docker.internal:host-gateway \
  --env-file "$tmp_env" \
  "${OLLAMA_HOST_OVERRIDE[@]}" \
  -v "$ROOT/news.json:/app/news.json" \
  "$IMAGE_NAME"
