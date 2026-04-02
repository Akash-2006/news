#!/bin/sh
set -e
cd /app

python news_scheduler.py &
sched_pid=$!

cleanup() {
  kill "$sched_pid" 2>/dev/null || true
}

trap cleanup INT TERM

python discord_runner.py
status=$?
cleanup
exit "$status"
