# /// script
# requires-python = ">=3.11"
# dependencies = ["ultralytics>=8.3", "opencv-python-headless>=4.10", "numpy"]
# ///
"""Prepare a real clip for the path overlay: person masks (YOLO segmentation) and frame-to-frame camera motion.

Run: uv run scripts/walk_prep.py source/IMG_0527.MOV 5.0 18.5 gen/walk/prep.npz
Output arrays: masks (frames x 960 x 540, 0 or 1, people), motion (frames x 2 x 3, affine from frame i-1 to i).
"""

import subprocess
import sys

import cv2
import numpy as np
from ultralytics import YOLO

source, start, end, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
width, height, fps = 1080, 1920, 30
pipe = subprocess.Popen(
    ["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(end - start), "-i", source, "-vf", f"fps={fps},scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
    stdout=subprocess.PIPE,
)
model = YOLO("yolo11m-seg.pt")
masks, motion = [], []
before = None

while True:
    raw = pipe.stdout.read(width * height * 3)

    if len(raw) < width * height * 3:
        break

    frame = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
    result = model.predict(frame, classes=[0], conf=0.25, imgsz=960, verbose=False)[0]
    mask = np.zeros((960, 540), np.uint8)

    if result.masks is not None:
        for one in result.masks.data.cpu().numpy():
            mask |= (cv2.resize(one, (540, 960)) > 0.5).astype(np.uint8)

    gray = cv2.cvtColor(cv2.resize(frame, (540, 960)), cv2.COLOR_BGR2GRAY)
    step = np.array([[1, 0, 0], [0, 1, 0]], np.float64)

    if before is not None:
        free = cv2.erode(1 - masks[-1], np.ones((15, 15), np.uint8))
        points = cv2.goodFeaturesToTrack(before, 400, 0.01, 8, mask=free)

        if points is not None and len(points) >= 12:
            moved, ok, _ = cv2.calcOpticalFlowPyrLK(before, gray, points, None)
            keep = ok.ravel() == 1
            found, _ = cv2.estimateAffinePartial2D(points[keep], moved[keep], method=cv2.RANSAC, ransacReprojThreshold=2)

            if found is not None:
                step = found.copy()
                step[:, 2] *= 2

    masks.append(mask)
    motion.append(step)
    before = gray

    if len(masks) % 60 == 0:
        print("frame", len(masks), flush=True)

np.savez_compressed(out, masks=np.array(masks), motion=np.array(motion))
print("done", len(masks))
