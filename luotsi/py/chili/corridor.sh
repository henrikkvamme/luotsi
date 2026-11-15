#!/usr/bin/env bash
# The venue corridor: a map from walk 1, and walks 1 + 2 reconstructed together to test
# the localizer on a walk the index has not seen.
set -uo pipefail
D="$(dirname "$0")"; . "$D/env.sh"
W="$LUOTSI_HOME/walks"; A="$W/luotsi-15-39-01Z"; B="$W/luotsi-15-39-31Z"; BOTH="$W/corridor-both"
rm -rf "$BOTH" && mkdir -p "$BOTH/cam0/data"
ln -s "$A"/cam0/data/*.jpg "$B"/cam0/data/*.jpg "$BOTH/cam0/data/"
{ echo "#timestamp [ns],filename"; grep -hv '^#' "$A/cam0/data.csv" "$B/cam0/data.csv" | sort -n; } > "$BOTH/cam0/data.csv"
SPLIT=$(python - "$A" "$B" <<'PY'
import sys
first = lambda d: min(int(l.split(",")[0]) for l in open(d + "/cam0/data.csv") if l.strip() and not l.startswith("#"))
print((first(sys.argv[2]) - first(sys.argv[1])) / 1e9 - 0.5)
PY
)
echo "second walk starts at $SPLIT s"
bash "$D/build.sh" "$A" corridor --name "Venue corridor" --fps 5 --device "Ray-Ban Meta Gen 2"
bash "$D/build.sh" "$BOTH" corridor-both --name "Venue corridor, both walks" --fps 5 --device "Ray-Ban Meta Gen 2"
python -m luotsi_world.evaluate "$LUOTSI_HOME/maps/corridor" "$LUOTSI_HOME/work/corridor/poses_floor.npz"
python -m luotsi_world.evaluate "$LUOTSI_HOME/maps/corridor-both" "$LUOTSI_HOME/work/corridor-both/poses_floor.npz" --second-walk-from "$SPLIT"
python -m luotsi_world.imu "$A" "$LUOTSI_HOME/work/corridor/poses_floor.npz"
grep -c "loop" "$LUOTSI_HOME/work/corridor-both/da3.log" || true
