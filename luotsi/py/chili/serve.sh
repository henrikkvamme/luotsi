#!/usr/bin/env bash
# The world service on chili: map builds on the GPU and live localization. Team port 8110.
#   cj run -n luotsi-world -g -c 6 -m 24G -t 12h -- bash luotsi/py/chili/serve.sh [--luotsi-url http://<host>:3210]
set -euo pipefail
. "$(dirname "$0")/env.sh"
exec python -m luotsi_world.cli serve --host 0.0.0.0 --port "${PORT:-8110}" --backend da3 --embedder salad --search siglip2 --refine --people \
  --maps "$LUOTSI_HOME/maps" --work "$LUOTSI_HOME/work" "$@"
