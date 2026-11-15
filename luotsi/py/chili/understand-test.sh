#!/usr/bin/env bash
# Object inventory and combined search on the test maps.
set -uo pipefail
. "$(dirname "$0")/env.sh"
for ID in table-1516 tum-room; do
  python -m luotsi_world.cli objects "$LUOTSI_HOME/maps/$ID"
done
python -m luotsi_world.cli find "$LUOTSI_HOME/maps/table-1516" "a laptop" "the black booth" "a tall round table" "a water bottle" "a fire extinguisher"
python -m luotsi_world.cli find "$LUOTSI_HOME/maps/tum-room" "a teddy bear" "a fire extinguisher"
