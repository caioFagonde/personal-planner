#!/usr/bin/env bash
set -euo pipefail

for cmd in git uv python docker ffmpeg syncthing docling; do
  if command -v "$cmd" >/dev/null 2>&1; then printf '[OK] %-10s %s\n' "$cmd" "$(command -v "$cmd")"; else printf '[OPTIONAL/MISSING] %s\n' "$cmd"; fi
done
python --version 2>/dev/null || true
docker compose version 2>/dev/null || true
printf '\nConfiguration is read from ASCEND_* variables / .env.\n'
printf 'Run `ascend init` to print the resolved database and vault paths.\n'
