#!/usr/bin/env bash
# Build one map on chili's GPU. From the monorepo root on the laptop:
#   cj run -n luotsi-build -g -c 8 -m 24G -t 60m -- bash luotsi/py/chili/build.sh <video-or-frames-dir> <map-id> [more build flags]
# The map directory lands in $LUOTSI_HOME/maps/<map-id>.
set -euo pipefail
. "$(dirname "$0")/env.sh"
SOURCE="$1"; ID="$2"; shift 2
python -m luotsi_world.cli build "$SOURCE" --id "$ID" --backend da3 --embedder salad --search siglip2 \
  --out "$LUOTSI_HOME/maps/$ID" --work "$LUOTSI_HOME/work/$ID" "$@"
python -m luotsi_world.cli objects "$LUOTSI_HOME/maps/$ID"
python -m luotsi_world.cli check "$LUOTSI_HOME/maps/$ID"
. /usr/local/share/cj/lib.sh 2>/dev/null && cj_mem_report || true
