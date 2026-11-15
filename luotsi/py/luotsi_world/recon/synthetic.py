"""Deterministic, nonmetric synthetic hall for CPU-only integration tests."""

from pathlib import Path

import cv2
import numpy as np

from .base import Reconstruction


def make_synthetic_frames(out_dir: Path, n: int = 160) -> None:
    """Write numbered 160x120 colour JPEG frames; times are inferred by the reader."""
    if n < 2:
        raise ValueError("At least two synthetic frames are needed")
    out_dir.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        image = np.full(
            (120, 160, 3),
            ((37 * i + 40) % 256, (71 * i + 90) % 256, (113 * i + 120) % 256),
            dtype=np.uint8,
        )
        cv2.putText(image, str(i), (15, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
        if not cv2.imwrite(str(out_dir / f"{i:06d}.jpg"), image):
            raise ValueError("Failed to write synthetic frame")


class SyntheticBackend:
    name = "synthetic"

    def reconstruct(
        self, frame_paths: list[Path], frame_times: np.ndarray, work_dir: Path
    ) -> Reconstruction:
        """Generate an obliquely rotated 14x9 metre hall and an open figure-eight walk."""
        n = len(frame_paths)
        if n < 2:
            raise ValueError("Synthetic reconstruction needs at least two frames")
        t = np.linspace(-np.pi / 2 + 0.15, 3 * np.pi / 2 - 0.15, n)
        centres = np.column_stack([7 + 5 * np.sin(t), 4.5 + 3 * np.sin(2 * t), np.full(n, 1.6)])
        tangent = np.column_stack([5 * np.cos(t), 6 * np.cos(2 * t), np.zeros(n)])
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]
        pitch = np.deg2rad(10)
        forward = tangent * np.cos(pitch) + np.array([0, 0, -np.sin(pitch)])
        right = np.cross(forward, [0, 0, 1])
        right /= np.linalg.norm(right, axis=1)[:, None]
        down = np.cross(forward, right)
        roll = 0.025 * np.sin(np.linspace(0, 4 * np.pi, n))
        rotated_right = right * np.cos(roll)[:, None] + down * np.sin(roll)[:, None]
        rotated_down = down * np.cos(roll)[:, None] - right * np.sin(roll)[:, None]
        poses = np.repeat(np.eye(4)[None], n, axis=0)
        poses[:, :3, :3] = np.stack([rotated_right, rotated_down, forward], axis=2)
        poses[:, :3, 3] = centres

        def surface(a: np.ndarray, b: np.ndarray, fixed: float, axis: int) -> np.ndarray:
            aa, bb = np.meshgrid(a, b)
            result = np.column_stack([aa.ravel(), bb.ravel()])
            return np.insert(result, axis, fixed, axis=1)

        x, y, z = np.linspace(0, 14, 57), np.linspace(0, 9, 37), np.linspace(0, 3, 13)
        floor = surface(x, y, 0, 2)
        parts = [
            floor,
            surface(y, z, 0, 0),
            surface(y, z, 14, 0),
            surface(x, z, 0, 1),
            surface(x, z, 9, 1),
        ]
        for bx, by in [(4.0, 2.0), (10.0, 6.0)]:
            xx, yy, zz = (
                np.linspace(bx, bx + 1, 6),
                np.linspace(by, by + 1, 6),
                np.linspace(0, 1.2, 7),
            )
            parts.extend(
                [
                    surface(xx, yy, 1.2, 2),
                    surface(yy, zz, bx, 0),
                    surface(yy, zz, bx + 1, 0),
                    surface(xx, zz, by, 1),
                    surface(xx, zz, by + 1, 1),
                ]
            )
        points = np.concatenate(parts)
        colors = np.clip(
            np.column_stack(
                [80 + points[:, 0] * 9, 70 + points[:, 1] * 15, 110 + points[:, 2] * 35]
            ),
            0,
            255,
        ).astype(np.uint8)
        point_frame = np.full(len(points), -1, dtype=np.int32)
        for i, centre in enumerate(centres):
            visible = (point_frame == -1) & (np.linalg.norm(points - centre, axis=1) <= 6)
            point_frame[visible] = i
        axis = np.array([1.0, 2.0, -0.5])
        axis /= np.linalg.norm(axis)
        rotation = cv2.Rodrigues(axis * np.deg2rad(25))[0]
        translation = np.array([2.7, -1.3, 4.2])
        poses[:, :3, :3] = rotation @ poses[:, :3, :3]
        poses[:, :3, 3] = 0.37 * centres @ rotation.T + translation
        points = (0.37 * points @ rotation.T + translation).astype(np.float32)
        intrinsics = np.repeat(np.array([[120.0, 0, 80], [0, 120, 60], [0, 0, 1]])[None], n, axis=0)
        return Reconstruction(
            self.name,
            frame_paths,
            np.asarray(frame_times),
            poses,
            intrinsics,
            points,
            colors,
            point_frame,
            False,
        )
