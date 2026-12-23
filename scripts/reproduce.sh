#!/bin/sh
# One command for the release check (S20). The L3 numbers replay from the local release bundle.
set -eu
cd "$(dirname "$0")/.."
uv sync --group crew --group mcp --group ml --group student
uv run pytest -q
uv run computers release check
uv run computers release prepare
uv run computers release reproduce
