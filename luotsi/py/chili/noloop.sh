#!/usr/bin/env bash
# The two-storey walks again without loop closure, to see whether the stair flights still fold.
set -uo pipefail
D="$(dirname "$0")"; . "$D/env.sh"
export LUOTSI_DA3_LOOP=0
python -m luotsi_world.cli build "$LUOTSI_HOME/walks/venue-joined" --id venue-noloop --name "Venue, no loop closure" \
  --fps 3 --backend da3 --embedder salad --search none --out "$LUOTSI_HOME/maps/venue-noloop" --work "$LUOTSI_HOME/work/venue-noloop"
python - <<'PY'
import json, os
m = json.load(open(os.environ["LUOTSI_HOME"] + "/maps/venue-noloop/map.json"))
z = [k["position"][2] for k in m["keyframes"]]
print("keyframes", len(z), "z every 6th:", [round(v, 1) for v in z[::6]])
print("crossings", sum(e["kind"] == "crossing" for e in m["edges"]))
PY
