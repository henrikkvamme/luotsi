#!/usr/bin/env bash
# Second-walk localization on the corridor with pose refinement, alternates and the filter.
set -uo pipefail
D="$(dirname "$0")"; . "$D/env.sh"
M="$LUOTSI_HOME/maps/corridor-both"; P="$LUOTSI_HOME/work/corridor-both/poses_floor.npz"; SPLIT="${1:-29.5}"
python -m luotsi_world.cli index "$M" --embedder salad
python -m luotsi_world.evaluate "$M" "$P" --second-walk-from "$SPLIT" --refine 2>&1 | grep -v INFO
