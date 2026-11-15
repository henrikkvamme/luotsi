#!/usr/bin/env bash
# Rebuild the two test maps and measure the localizer on each.
set -uo pipefail
D="$(dirname "$0")"
bash "$D/build.sh" /bulk/shared/luotsi/walks/luotsi-1516 table-1516 --name "Table, glasses" --fps 5 --device "Meta Ray-Ban Display"
bash "$D/build.sh" /bulk/shared/luotsi/data/tum-room/frames tum-room --name "TUM room" --fps 5
. "$D/env.sh"
for ID in table-1516 tum-room; do
  python -m luotsi_world.evaluate "$LUOTSI_HOME/maps/$ID" "$LUOTSI_HOME/work/$ID/poses_floor.npz"
done
python -m luotsi_world.imu /bulk/shared/luotsi/walks/luotsi-1516 "$LUOTSI_HOME/work/table-1516/poses_floor.npz"
