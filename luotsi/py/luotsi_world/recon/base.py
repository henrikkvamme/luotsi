"""The one shape every reconstruction backend returns.

A backend (Depth Anything 3 streaming, VGGT-SLAM, MASt3R-SLAM, the synthetic walk)
turns an ordered list of frames into camera poses and a coloured point cloud in its
own world frame. Everything after it (floor frame, keyframes, walk graph, PLY,
map.json) reads only this shape, so a new model is one new backend file.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class Reconstruction:
    """Poses and points in the backend's world frame.

    Cameras use the OpenCV convention: x right, y down, z forward.
    """

    name: str
    """Method name for map.json source.reconstruction, such as "da3-streaming"."""

    frame_paths: list[Path]
    """N input frames, in walk order."""

    frame_times: np.ndarray
    """(N,) float64, seconds since the start of the walk."""

    c2w: np.ndarray
    """(N, 4, 4) float64, camera-to-world for each frame."""

    intrinsics: np.ndarray
    """(N, 3, 3) float64 pinhole matrices, for the resolution the backend ran at."""

    points: np.ndarray
    """(M, 3) float32 world points."""

    colors: np.ndarray
    """(M, 3) uint8 RGB."""

    point_frame: np.ndarray
    """(M,) int32, index of the frame that produced each point, or -1 when unknown."""

    metric: bool
    """True when one world unit is already one metre."""

    def __post_init__(self) -> None:
        n = len(self.frame_paths)
        m = self.points.shape[0]
        assert self.frame_times.shape == (n,), self.frame_times.shape
        assert self.c2w.shape == (n, 4, 4), self.c2w.shape
        assert self.intrinsics.shape == (n, 3, 3), self.intrinsics.shape
        assert self.points.shape == (m, 3), self.points.shape
        assert self.colors.shape == (m, 3) and self.colors.dtype == np.uint8
        assert self.point_frame.shape == (m,), self.point_frame.shape


class Backend(Protocol):
    name: str

    def reconstruct(
        self, frame_paths: list[Path], frame_times: np.ndarray, work_dir: Path
    ) -> Reconstruction: ...
