#!/usr/bin/env bash
set -euo pipefail
set +x
cd "$(dirname "$0")"
exec uv run --script build.py "$@"
