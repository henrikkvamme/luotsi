"""The gold guidance line on the real walk clip: target tracking, floor projection, people in front of the line.

All positions are in source pixels (1080x1920) and source seconds of IMG_0527.MOV.
"""

import cv2
import numpy as np

SRC_W, SRC_H = 1080, 1920
PREP_START = 5.0
FPS = 30
GOLD = np.array([240, 185, 166], np.float32) / 255
AMBER = np.array([255, 255, 255], np.float32) / 255

A, C = 3.243, 4.32
TARGET_KEYS = [
    (5.0, 150 * A, 265 * A),
    (5.5, 165 * A, 275 * A),
    (6.0, 165 * A, 275 * A),
    (6.5, 160 * A, 275 * A),
    (7.0, 160 * A, 270 * A),
    (7.5, 150 * A, 270 * A),
    (8.0, 135 * A, 277 * A),
    (8.5, 150 * A, 280 * A),
    (9.0, 185 * A, 285 * A),
    (9.5, 190 * A, 290 * A),
    (10.0, 215 * A, 295 * A),
    (10.5, 210 * A, 305 * A),
    (11.0, 212 * A, 310 * A),
    (11.5, 218 * A, 315 * A),
    (12.0, 225 * A, 320 * A),
    (12.5, 265 * A, 320 * A),
    (13.0, 250 * A, 330 * A),
    (13.5, 210 * A, 375 * A),
    (14.0, 225 * A, 382 * A),
    (14.5, 190 * A, 397 * A),
    (15.0, 150 * A, 407 * A),
    (15.5, 120 * C, 300 * C),
    (16.0, 115 * C, 330 * C),
    (16.5, 100 * C, 360 * C),
    (17.0, 107 * C, 390 * C),
    (17.5, 125 * C, 430 * C),
    (18.0, 110 * C, 470 * C),
]
HORIZON_KEYS = [(5.0, 616), (10.0, 616), (12.0, 600), (14.0, 650), (15.5, 560), (18.0, 520)]
DISTANCE_KEYS = [(5.0, 24.0), (9.3, 16.5), (11.5, 13.0), (15.5, 5.0), (18.0, 1.4)]
EYE = 1.6


def load_keys(path):
    """Replace the hand keys above with keys from a JSON file, when it exists."""
    import json
    from pathlib import Path

    file = Path(path)

    if not file.exists():
        return

    data = json.loads(file.read_text())
    TARGET_KEYS[:] = [tuple(row) for row in data["target"]]
    HORIZON_KEYS[:] = [tuple(row) for row in data.get("horizon", HORIZON_KEYS)]
    DISTANCE_KEYS[:] = [tuple(row) for row in data.get("distance", DISTANCE_KEYS)]


class Walk:
    def __init__(self, prep_path):
        prep = np.load(prep_path)
        self.masks = prep["masks"]
        self.drift = np.cumsum(prep["motion"][:, :, 2], axis=0)
        self.count = len(self.masks)

    def index(self, t):
        return int(np.clip(round((t - PREP_START) * FPS), 0, self.count - 1))

    def drift_at(self, t):
        position = np.clip((t - PREP_START) * FPS, 0, self.count - 1)
        low = int(np.floor(position))
        high = min(low + 1, self.count - 1)
        part = position - low

        return self.drift[low] * (1 - part) + self.drift[high] * part

    def locked(self, keys, t):
        times = np.array([key[0] for key in keys])
        free = np.array([np.array(key[1:]) - self.drift_at(key[0])[: len(key) - 1] for key in keys])
        value = np.array([np.interp(t, times, free[:, column]) for column in range(free.shape[1])])

        return value + self.drift_at(t)[: len(value)]

    def target(self, t):
        return self.locked(TARGET_KEYS, t)

    def horizon(self, t):
        times = np.array([key[0] for key in HORIZON_KEYS])
        free = np.array([key[1] - self.drift_at(key[0])[1] for key in HORIZON_KEYS])

        return float(np.interp(t, times, free) + self.drift_at(t)[1])

    def distance(self, t):
        return float(np.interp(t, *zip(*DISTANCE_KEYS)))

    def mask(self, t, size):
        soft = cv2.resize(self.masks[self.index(t)] * 255, size, interpolation=cv2.INTER_LINEAR)
        soft = cv2.dilate(soft, np.ones((5, 5), np.uint8))

        return cv2.GaussianBlur(soft, (0, 0), 2).astype(np.float32) / 255


def smooth(low, high, value):
    part = np.clip((value - low) / (high - low), 0, 1)

    return part * part * (3 - 2 * part)


def draw_route(frame, walk, t, wait=0.0, alpha=1.0, pulse=0.0):
    """Add the floor line to a float RGB frame (0..1) that shows the source frame at time t, at any size."""
    height, width = frame.shape[:2]
    scale = width / SRC_W
    tx, ty = walk.target(t) * scale
    horizon = walk.horizon(t) * scale
    metres = walk.distance(t)
    drop = max(ty - horizon, 20 * scale)
    lens = drop * metres / EYE
    centre = width / 2
    side = (tx - centre) * metres / lens
    spacing = 0.55
    core = np.zeros((height, width), np.float32)
    near = EYE * lens / (height * 1.15 - horizon)
    steps = np.arange(metres % spacing, metres, spacing)

    def project(along):
        bend = side * smooth(0.12, 1.0, along / metres) ** 1.25
        return centre + lens * bend / along, horizon + lens * EYE / along

    stop = 3.2
    line = [project(along) for along in np.linspace(max(near, 0.6), metres, 60)]
    points = np.array(line, np.float32).reshape(-1, 1, 2)

    for index in range(len(line) - 1):
        along = np.linspace(max(near, 0.6), metres, 60)[index]
        thick = max(1, int(round(0.05 * lens / along)))
        dim = 0.22 * (0.35 if wait > 0 and along > stop else 1) * (1 - 0.5 * wait)
        cv2.line(core, tuple(points[index, 0].astype(int)), tuple(points[index + 1, 0].astype(int)), dim, thick, cv2.LINE_AA)

    for along in steps:
        if along < near:
            continue

        x, y = project(along)
        radius = 0.085 * lens / along
        gain = smooth(0, 1.2, metres - along + 0.6) * (1.0 if along < 12 else 0.75)

        if wait > 0 and along > stop:
            gain *= 1 - 0.75 * wait

        cv2.ellipse(core, (int(x), int(y)), (max(1, int(radius)), max(1, int(radius * 0.42))), 0, 0, 360, float(gain), -1, cv2.LINE_AA)

    if wait > 0:
        x, y = project(stop)
        half = 0.9 * lens / stop
        cv2.ellipse(core, (int(x), int(y)), (int(half), int(half * 0.16)), 0, 0, 360, float(wait), max(2, int(3 * scale * 2)), cv2.LINE_AA)
    else:
        ring = 0.55 * lens / metres * (1 + 0.25 * pulse)
        cv2.ellipse(core, (int(tx), int(ty)), (max(2, int(ring)), max(1, int(ring * 0.36))), 0, 0, 360, 1.0, max(1, int(2 * scale * 2)), cv2.LINE_AA)

    hidden = walk.mask(t, (width, height))
    core *= 1 - hidden
    glow = cv2.GaussianBlur(core, (0, 0), 9 * scale * 1.8) * 1.6 + cv2.GaussianBlur(core, (0, 0), 28 * scale * 1.8) * 1.1
    colour = GOLD * (1 - wait) + AMBER * wait
    light = (np.clip(core, 0, 1)[..., None] * (colour * 0.55 + 0.45) + glow[..., None] * colour) * alpha

    return 1 - (1 - frame) * (1 - np.clip(light, 0, 1)), (tx, ty, metres)
