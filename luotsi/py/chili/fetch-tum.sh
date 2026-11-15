#!/usr/bin/env bash
# Test walk with ground truth: TUM RGB-D freiburg1_room (a handheld loop around an office, 640x480).
# Writes every 6th frame (about 5 fps) to $LUOTSI_HOME/data/tum-room/frames with times.txt.
set -euo pipefail
LUOTSI_HOME="${LUOTSI_HOME:-/bulk/shared/luotsi}"
D="$LUOTSI_HOME/data/tum-room"; mkdir -p "$D" && cd "$D"
[ -d rgbd_dataset_freiburg1_room ] || { curl -L --fail --retry 3 -o room.tgz https://cvg.cit.tum.de/rgbd/dataset/freiburg1/rgbd_dataset_freiburg1_room.tgz && tar xzf room.tgz && rm room.tgz; }
rm -rf frames && mkdir frames
ls rgbd_dataset_freiburg1_room/rgb/*.png | sort | awk 'NR % 6 == 1' > picked.txt
first=$(basename "$(head -1 picked.txt)" .png); i=0
while read -r f; do
  ln -s "$PWD/$f" "frames/$(printf %06d $i).png"
  echo "$(basename "$f" .png) $first" | awk '{printf "%.4f\n", $1 - $2}' >> frames/times.txt
  i=$((i+1))
done < picked.txt
echo "frames: $i"; tail -1 frames/times.txt
