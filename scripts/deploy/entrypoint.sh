#!/usr/bin/env bash
# Container entrypoint: optional LLM provider probe, then uvicorn (one worker: sessions live in memory).
set -euo pipefail

if [[ -n "${LLM_PREFER_PROVIDER:-}" ]]; then
  if python -m llm.probe "$LLM_PREFER_PROVIDER"; then
    export LLM_PROVIDER="$LLM_PREFER_PROVIDER"
    echo "entrypoint: using provider $LLM_PREFER_PROVIDER" >&2
  else
    echo "entrypoint: provider $LLM_PREFER_PROVIDER unavailable, staying on config default" >&2
  fi
fi

# forwarded-allow-ips="*" is safe only because the app port is not published: only Caddy can reach it.
exec uvicorn api.main:app --app-dir src --host 0.0.0.0 --port 8080 --workers 1 \
  --proxy-headers --forwarded-allow-ips="*"
