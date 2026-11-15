"""Pose conversion and walk keyframes in the metre, z-up floor frame."""

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class Keyframes:
    """Selected camera centres (metres), xyzw rotations, headings (radians) and times (seconds)."""

    frame_index: np.ndarray
    position: np.ndarray
    rotation_xyzw: np.ndarray
    heading: np.ndarray
    t: np.ndarray


def rotation_to_quaternion(rotation: np.ndarray) -> np.ndarray:
    """Convert camera-to-floor rotation to a unit xyzw quaternion with w >= 0."""
    r = np.asarray(rotation, dtype=np.float64)
    # The largest component branch is stable even for rotations near pi.
    values = np.array(
        [
            1 + r[0, 0] - r[1, 1] - r[2, 2],
            1 - r[0, 0] + r[1, 1] - r[2, 2],
            1 - r[0, 0] - r[1, 1] + r[2, 2],
            1 + np.trace(r),
        ]
    )
    i = int(np.argmax(values))
    q = np.zeros(4)
    q[i] = np.sqrt(max(values[i], 0)) / 2
    d = 4 * q[i]
    if i == 3:
        q[:3] = [r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]]
        q[:3] /= d
    else:
        j, k = (i + 1) % 3, (i + 2) % 3
        q[j] = (r[j, i] + r[i, j]) / d
        q[k] = (r[k, i] + r[i, k]) / d
        q[3] = (r[k, j] - r[j, k]) / d
    q /= np.linalg.norm(q)
    return -q if q[3] < 0 else q


def quaternion_to_rotation(q: np.ndarray) -> np.ndarray:
    """Convert a nonzero xyzw quaternion to a camera-to-floor rotation."""
    q = np.asarray(q, dtype=np.float64)
    norm = np.linalg.norm(q)
    if norm == 0:
        raise ValueError("Zero quaternion")
    x, y, z, w = q / norm
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def select_keyframes(
    c2w_floor: np.ndarray,
    times: np.ndarray,
    step_m: float = 0.5,
    turn_rad: float = math.radians(35),
) -> Keyframes:
    """Select on xy distance or wrapped forward-heading change, always starting at frame 0."""
    if len(c2w_floor) == 0 or len(times) != len(c2w_floor):
        raise ValueError("Expected at least one pose and one time per pose")
    position = c2w_floor[:, :3, 3]
    heading = np.arctan2(c2w_floor[:, 1, 2], c2w_floor[:, 0, 2])
    selected = [0]
    for i in range(1, len(position)):
        last = selected[-1]
        turn = abs(
            math.atan2(math.sin(heading[i] - heading[last]), math.cos(heading[i] - heading[last]))
        )
        if np.linalg.norm(position[i, :2] - position[last, :2]) >= step_m or turn >= turn_rad:
            selected.append(i)
    if np.linalg.norm(position[-1, :2] - position[selected[-1], :2]) > 0.1:
        selected.append(len(position) - 1)
    indices = np.asarray(selected, dtype=int)
    return Keyframes(
        indices,
        position[indices],
        np.stack([rotation_to_quaternion(r) for r in c2w_floor[indices, :3, :3]]),
        heading[indices],
        np.asarray(times)[indices],
    )
