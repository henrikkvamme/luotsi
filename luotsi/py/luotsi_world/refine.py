"""From "nearest keyframe" to a position: the live frame's pose against the map.

Retrieval answers with a keyframe, so its accuracy stops at the keyframe spacing and its
heading is that of the mapping walk. Here the live frame goes through the reconstruction
model together with the matched keyframe and its neighbours on the walk. The model gives
the pose of every image in one frame of its own; the keyframes' poses on the map are
known, so the live frame's pose on the map follows: where the wearer stands and which way
the head points, from one frame.

Needs the GPU box: the Depth Anything 3 model stays loaded (about 7 GB).
"""

from __future__ import annotations

import json
import math
import os
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from luotsi_world.embed import read_rgb
from luotsi_world.keyframes import quaternion_to_rotation, rotation_to_quaternion
from luotsi_world.recon.da3_streaming import DEFAULT_DA3_DIR

MIN_SUPPORT = 0.05
"""From measurement (`evaluate.py --refine` on the corridor's return walk): every pose more
than 3 m off had a support of 0, and of the poses with at least 0.05, 80 % were within 1 m."""


@dataclass
class Pose:
    position: list[float]
    """Floor-frame metres."""
    heading: float
    """Radians on the floor, counter-clockwise from +x: where the head points."""
    keyframe: int
    """The nearest keyframe to `position`."""
    moved_m: float
    """Floor distance from the matched keyframe: how much the refinement changed the answer."""
    support: float = 1.0
    """Share of the live frame that the matched keyframe also sees, at the same depth."""
    rotation: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
    """qx, qy, qz, qw from the camera frame (OpenCV axes) to the floor frame, as in map.json."""


def keyframe_pose(keyframe: Mapping[str, Any]) -> np.ndarray:
    """Camera-to-floor 4x4 of a map keyframe."""
    pose = np.eye(4)
    pose[:3, :3] = quaternion_to_rotation(np.array(keyframe["rotation"]))
    pose[:3, 3] = keyframe["position"]
    return pose


def place(
    model_c2w: np.ndarray, anchor_poses: Sequence[np.ndarray], metric: bool = True
) -> np.ndarray:
    """The map pose of the last image, given model poses of [anchors..., query].

    `model_c2w` is (n + 1, 4, 4) in the model's frame and `anchor_poses` the n known
    camera-to-floor poses, the matched keyframe first. The query is carried over through
    the first anchor. The model's scale is checked against the anchors: when two of them
    stand at least 15 cm apart on the map, the ratio of the map distance to the model
    distance rescales the step from the anchor to the query.
    """
    anchor_model, query_model = model_c2w[0], model_c2w[-1]
    ratios = [
        float(np.linalg.norm(pose[:3, 3] - anchor_poses[0][:3, 3]))
        / max(float(np.linalg.norm(model[:3, 3] - anchor_model[:3, 3])), 1e-6)
        for pose, model in zip(anchor_poses[1:], model_c2w[1:-1], strict=True)
        if np.linalg.norm(pose[:3, 3] - anchor_poses[0][:3, 3]) >= 0.15
    ]
    scale = float(np.median(ratios)) if ratios else 1.0
    if not ratios and not metric:
        raise ValueError("A model without metric scale needs two anchors that stand apart")
    step = np.linalg.inv(anchor_model) @ query_model
    step[:3, 3] *= scale
    return anchor_poses[0] @ step


def support(
    depth_q: np.ndarray,
    k_q: np.ndarray,
    c2w_q: np.ndarray,
    depth_a: np.ndarray,
    k_a: np.ndarray,
    c2w_a: np.ndarray,
    step: int = 8,
    tolerance: float = 0.12,
) -> float:
    """How much of the query view the anchor view confirms, 0 to 1.

    The model gives a pose for any pair of images, also for two that show different
    places. A pose is believable when the two depth maps agree under it: each sampled
    query pixel is carried into the anchor camera, and counts when it lands inside the
    anchor image at the depth the anchor itself sees there (within `tolerance`).
    """
    height, width = depth_q.shape
    v, u = np.mgrid[step // 2 : height : step, step // 2 : width : step]
    z = depth_q[v, u].astype(np.float64).ravel()
    u, v = u.ravel().astype(np.float64), v.ravel().astype(np.float64)
    valid = np.isfinite(z) & (z > 0.05)
    if not valid.any():
        return 0.0
    camera = np.stack([(u - k_q[0, 2]) / k_q[0, 0] * z, (v - k_q[1, 2]) / k_q[1, 1] * z, z], axis=1)
    world = camera @ c2w_q[:3, :3].T + c2w_q[:3, 3]
    w2c_a = np.linalg.inv(c2w_a)
    seen = world @ w2c_a[:3, :3].T + w2c_a[:3, 3]
    depth = seen[:, 2]
    ahead = valid & (depth > 0.05)
    safe = np.where(ahead, depth, 1.0)
    column = np.round(k_a[0, 0] * seen[:, 0] / safe + k_a[0, 2]).astype(int)
    row = np.round(k_a[1, 1] * seen[:, 1] / safe + k_a[1, 2]).astype(int)
    rows, columns = depth_a.shape
    inside = ahead & (column >= 0) & (column < columns) & (row >= 0) & (row < rows)
    there = depth_a[np.clip(row, 0, rows - 1), np.clip(column, 0, columns - 1)]
    agree = inside & (np.abs(there - depth) < tolerance * depth)
    return float(agree.sum() / valid.sum())


class LockedModel:
    """The model with one inference at a time: live refinement and a map build share it."""

    def __init__(self, model: Any, lock: threading.Lock) -> None:
        self._model = model
        self._lock = lock

    def inference(self, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return self._model.inference(*args, **kwargs)

    def load_state_dict(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def eval(self) -> LockedModel:
        return self

    def to(self, *_args: Any, **_kwargs: Any) -> LockedModel:
        return self

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)


class PoseRefiner:
    """Depth Anything 3, loaded once, used on a few images at a time."""

    def __init__(self, process_res: int = 504) -> None:
        try:
            import torch
            from depth_anything_3.api import DepthAnything3
            from safetensors.torch import load_file
        except ImportError as error:
            raise RuntimeError(
                "Pose refinement needs the GPU environment (chili/setup.sh)."
            ) from error

        weights = (
            Path(os.environ.get("LUOTSI_DA3_DIR", DEFAULT_DA3_DIR)) / "da3_streaming" / "weights"
        )
        self.torch = torch
        self.model = DepthAnything3(**json.loads((weights / "config.json").read_text()))
        self.model.load_state_dict(load_file(weights / "model.safetensors"), strict=False)
        self.model = self.model.to("cuda" if torch.cuda.is_available() else "cpu").eval()
        self.process_res = process_res
        self.lock = threading.Lock()
        self.last_depth: np.ndarray | None = None
        self.model = LockedModel(self.model, self.lock)

    def infer(self, images: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Camera-to-model 4x4, depth map and pinhole matrix for each RGB image, in one frame."""
        with self.torch.inference_mode():
            prediction = self.model.inference(images, process_res=self.process_res)
        w2c = np.tile(np.eye(4), (len(images), 1, 1))
        w2c[:, :3, :] = np.asarray(prediction.extrinsics, dtype=np.float64)[:, :3, :]
        return (
            np.linalg.inv(w2c),
            np.asarray(prediction.depth, dtype=np.float64),
            np.asarray(prediction.intrinsics, dtype=np.float64),
        )

    def poses(self, images: list[np.ndarray]) -> np.ndarray:
        return self.infer(images)[0]

    def refine(
        self,
        venue: Mapping[str, Any],
        map_dir: Path,
        keyframe: int,
        query_rgb: np.ndarray,
        max_move_m: float = 4.0,
        min_support: float = MIN_SUPPORT,
    ) -> Pose | None:
        """The pose of a live frame that retrieval matched to `keyframe`, or None.

        None means the answer is not believable: the model put the frame more than
        `max_move_m` from the keyframe it is supposed to look like, or the keyframe confirms
        less than `min_support` of what the frame sees.
        """
        keyframes = venue["keyframes"]
        anchors = [
            index
            for index in (keyframe, keyframe - 2, keyframe + 2)
            if 0 <= index < len(keyframes) and keyframes[index]["image"] is not None
        ]
        if not anchors or anchors[0] != keyframe:
            return None
        images = [read_rgb(map_dir / keyframes[index]["image"]) for index in anchors]
        model_c2w, depth, pinhole = self.infer([*images, query_rgb])
        # Metric depth of the live frame, kept for whoever asks what stands in the way.
        self.last_depth = depth[-1]
        pose = place(model_c2w, [keyframe_pose(keyframes[index]) for index in anchors])
        confirmed = support(
            depth[-1], pinhole[-1], model_c2w[-1], depth[0], pinhole[0], model_c2w[0]
        )
        positions = np.array([k["position"] for k in keyframes], dtype=np.float64)
        moved = float(np.linalg.norm(pose[:2, 3] - positions[keyframe][:2]))
        if not np.isfinite(pose).all() or moved > max_move_m or confirmed < min_support:
            return None
        return Pose(
            position=[round(float(v), 3) for v in pose[:3, 3]],
            heading=round(math.atan2(pose[1, 2], pose[0, 2]), 4),
            # In 3D: on stairs and between storeys the nearest camera on the plan is not the nearest.
            keyframe=int(np.argmin(np.linalg.norm(positions - pose[:3, 3], axis=1))),
            moved_m=round(moved, 3),
            support=round(confirmed, 3),
            rotation=[round(float(v), 5) for v in rotation_to_quaternion(pose[:3, :3])],
        )
