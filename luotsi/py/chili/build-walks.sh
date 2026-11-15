#!/usr/bin/env bash
# One map from several glasses recordings of the same venue (EuRoC folders under $LUOTSI_HOME/walks).
#   cj run -n luotsi-venue -g -c 8 -m 24G -t 60m -- bash luotsi/py/chili/build-walks.sh <map-id> "<name>" <fps> <walk> [<walk> ...]
# The recordings share the phone's monotonic clock, so their frames sort into one walk.
set -euo pipefail
D="$(dirname "$0")"; . "$D/env.sh"
ID="$1"; NAME="$2"; FPS="$3"; shift 3
JOINED="$LUOTSI_HOME/walks/$ID-joined"
rm -rf "$JOINED" && mkdir -p "$JOINED/cam0/data"
echo "#timestamp [ns],filename" > "$JOINED/cam0/data.csv"
for WALK in "$@"; do
  ln -s "$LUOTSI_HOME/walks/$WALK"/cam0/data/*.jpg "$JOINED/cam0/data/"
  grep -v '^#' "$LUOTSI_HOME/walks/$WALK/cam0/data.csv" >> "$JOINED/cam0/data.csv"
done
bash "$D/build.sh" "$JOINED" "$ID" --name "$NAME" --fps "$FPS" --device "Ray-Ban Meta Gen 2"
python -m luotsi_world.evaluate "$LUOTSI_HOME/maps/$ID" "$LUOTSI_HOME/work/$ID/poses_floor.npz" --every 3
