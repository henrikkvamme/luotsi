#!/usr/bin/env bash
# The gate for the luotsi_world package (other scripts in py/ have their own owners): format, lint (Ruff), types (ty), tests. All from Astral's toolchain through uv.
set -euo pipefail
cd "$(dirname "$0")"
uv run ruff format --check luotsi_world tests
uv run ruff check luotsi_world tests
uv run ty check luotsi_world tests
uv run pytest -q
