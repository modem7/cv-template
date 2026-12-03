#!/usr/bin/env bash
set -euo pipefail
set +x
# Keep the caller's directory so relative --ad and folder paths still resolve.
export LETTER_CWD="$PWD"
cd "$(dirname "$0")"
exec uv run --script new_letter.py "$@"
