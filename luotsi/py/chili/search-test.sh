#!/usr/bin/env bash
# Build the place index and the open-vocabulary search index of a map, then run some queries.
#   cj run -n luotsi-search -g -c 6 -m 16G -t 20m -w -- bash luotsi/py/chili/search-test.sh <map-id> "query one" "query two"
set -euo pipefail
. "$(dirname "$0")/env.sh"
ID="$1"; shift
python -m luotsi_world.cli index "$LUOTSI_HOME/maps/$ID" --embedder dinov2
python - "$LUOTSI_HOME/maps/$ID" "$@" <<'PY'
import sys, time
from pathlib import Path
from luotsi_world.search import SigLip2Embedder, VenueSearch, build_search_index

map_dir = Path(sys.argv[1])
embedder = SigLip2Embedder()
start = time.time()
rows = build_search_index(map_dir, embedder)
print(f"search index: {rows} crops in {time.time() - start:.1f} s")
search = VenueSearch(map_dir, embedder)
for query in sys.argv[2:]:
    start = time.time()
    hits = search.find(query)
    print(f"{query!r} ({(time.time() - start) * 1000:.0f} ms)")
    for hit in hits:
        print("   ", hit.as_dict())
PY
. /usr/local/share/cj/lib.sh 2>/dev/null && cj_mem_report || true
