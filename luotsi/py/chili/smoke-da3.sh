#!/usr/bin/env bash
# Run only the DA3 backend on a frames directory and print what came back.
#   cj run -n luotsi-smoke -g -c 8 -m 24G -t 30m -w -- bash luotsi/py/chili/smoke-da3.sh <frames-dir> <name>
set -euo pipefail
. "$(dirname "$0")/env.sh"
python - "$1" "$LUOTSI_HOME/work/smoke-$2" <<'PY'
import sys, time
from pathlib import Path
import numpy as np
from luotsi_world.recon.da3_streaming import Da3StreamingBackend

frames = sorted(p for p in Path(sys.argv[1]).iterdir() if p.suffix.lower() in (".jpg", ".png"))
times_file = Path(sys.argv[1]) / "times.txt"
times = np.loadtxt(times_file) if times_file.exists() else np.arange(len(frames)) / 3.0
work = Path(sys.argv[2]); work.mkdir(parents=True, exist_ok=True)
start = time.time()
recon = Da3StreamingBackend().reconstruct(frames, times, work)
centres = recon.c2w[:, :3, 3]
steps = np.linalg.norm(np.diff(centres, axis=0), axis=1)
print(f"frames {len(frames)}  seconds {time.time() - start:.0f}  points {len(recon.points)}")
print(f"path length {steps.sum():.2f} m  median step {np.median(steps):.3f} m  start-to-end {np.linalg.norm(centres[-1] - centres[0]):.2f} m")
print("extent of the cloud (5..95 %):", np.round(np.percentile(recon.points, 95, axis=0) - np.percentile(recon.points, 5, axis=0), 2))
print("focal px:", np.round(np.median(recon.intrinsics[:, 0, 0]), 1), "rotation det:", np.round(np.linalg.det(recon.c2w[:, :3, :3]).mean(), 4))
np.savez_compressed(work / "smoke.npz", c2w=recon.c2w, intrinsics=recon.intrinsics, times=recon.frame_times,
                    points=recon.points, colors=recon.colors, point_frame=recon.point_frame)
PY
grep -v "it/s\|%|" "$LUOTSI_HOME/work/smoke-$2/da3.log" | tail -5
. /usr/local/share/cj/lib.sh 2>/dev/null && cj_mem_report || true
nvidia-smi --query-gpu=memory.used --format=csv,noheader || true
