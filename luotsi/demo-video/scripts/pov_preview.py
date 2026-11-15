# /// script
# requires-python = ">=3.11"
# dependencies = ["opencv-python-headless>=4.10", "numpy"]
# ///
"""Contact sheet of the walk with the gold line, to check the target keys by eye.

Run: uv run scripts/pov_preview.py gen/walk/preview.jpg 6 18 0.5
"""

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import pov

root = Path(__file__).resolve().parent.parent
out, start, end, step = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
pov.load_keys(root / "audio" / ".." / "pov-keys.json")
walk = pov.Walk(root / "gen/walk/prep.npz")
width, height = 432, 768
tiles = []

for t in np.arange(start, end + 0.001, step):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(root / "source/IMG_0527.MOV"), "-frames:v", "1", "-vf", f"scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    frame = np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(np.float32) / 255
    wait = 1.0 if 9.6 < t < 11.2 else 0.0
    drawn, (tx, ty, metres) = pov.draw_route(frame, walk, float(t), wait=wait)
    image = cv2.cvtColor((drawn * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
    cv2.putText(image, f"{t:.1f}s {metres:.0f}m", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    cv2.line(image, (0, int(walk.horizon(float(t)) * width / 1080)), (30, int(walk.horizon(float(t)) * width / 1080)), (0, 0, 255), 2)
    tiles.append(image)

columns = 9
rows = [np.hstack(tiles[i : i + columns] + [np.zeros_like(tiles[0])] * (columns - len(tiles[i : i + columns]))) for i in range(0, len(tiles), columns)]
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])
