"""Backend-independent reconstruction-to-map pipeline, using floor-frame metres."""

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .embed import Embedder, build_index
from .floor import apply, apply_pose, fit_floor
from .frames import extract_frames, list_frames
from .graph import build_edges
from .imu import camera_from_imu, read_walk_imu, up_in_world
from .keyframes import select_keyframes
from .mapdir import write_map
from .ply import prepare_cloud
from .recon.base import Backend
from .types import VenueMap


def get_backend(name: str) -> Backend:
    """Import GPU reconstruction only when explicitly requested."""
    if name == "synthetic":
        from .recon.synthetic import SyntheticBackend

        return SyntheticBackend()
    if name == "da3":
        try:
            from .recon.da3_streaming import Da3StreamingBackend
        except ImportError as error:
            raise RuntimeError(
                "da3 requires the optional da3_streaming backend and its GPU dependencies"
            ) from error
        return Da3StreamingBackend()
    raise ValueError(f"Unknown backend: {name}")


def build_map(
    source: Path,
    out_dir: Path,
    map_id: str,
    name: str,
    backend: Backend,
    work_dir: Path,
    fps: float = 3.0,
    device: str = "unknown",
    embedder: Embedder | None = None,
    on_stage: Callable[[str, float], None] | None = None,
    log: Callable[[str], None] | None = None,
) -> VenueMap:
    """Build a contract map from a video or chronological frames directory."""
    stages = ["frames", "reconstruct", "floor", "keyframes", "cloud", "write"]
    if embedder is not None:
        stages.append("index")

    def report(stage: str, complete: bool = False) -> None:
        if on_stage:
            on_stage(stage, (stages.index(stage) + int(complete)) / len(stages))

    def message(sentence: str) -> None:
        if log:
            log(sentence)

    work_dir.mkdir(parents=True, exist_ok=True)
    report("frames")
    paths, times = (
        list_frames(source, fps)
        if source.is_dir()
        else extract_frames(source, work_dir / "frames", fps)
    )
    message(f"Frames: kept {len(paths)} frames from {source.name}.")
    report("reconstruct")
    recon = backend.reconstruct(paths, times, work_dir)
    np.savez(
        work_dir / "recon.npz", c2w=recon.c2w, intrinsics=recon.intrinsics, times=recon.frame_times
    )
    message(
        f"Reconstruct: {recon.name} produced {len(recon.c2w)} poses and {len(recon.points)} points."
    )
    report("floor")
    up_hint = None
    imu = read_walk_imu(source) if source.is_dir() else None
    if imu is not None:
        # Gravity from the glasses beats a plane fitted to the cloud: it does not tilt.
        try:
            mounting, pairs = camera_from_imu(recon.c2w, recon.frame_times, imu[0], imu[1])
            up_hint, spread = up_in_world(recon.c2w, recon.frame_times, imu[0], imu[2], mounting)
            message(
                f"IMU: up from gravity over {pairs} frame pairs, the frames agree to {spread:.1f} degrees."
            )
            if spread > 15.0:
                up_hint = None
                message("IMU: that is too loose to trust; the floor is fitted from the cloud.")
        except ValueError as error:
            message(f"IMU: not used ({error}).")
    floor = fit_floor(recon, up_hint=up_hint)
    poses = apply_pose(floor.transform, recon.c2w)
    # Floor-frame poses of every frame, for checks against other sensors (IMU yaw).
    np.savez(
        work_dir / "poses_floor.npz",
        c2w=poses,
        times=recon.frame_times,
        paths=np.array([str(path.resolve()) for path in recon.frame_paths]),
    )
    message(
        f"Floor: camera height {floor.camera_height:.2f} m, inlier ratio {floor.inlier_ratio:.1%}, scale {floor.scale:.3f}, {'plausible' if floor.plausible else 'implausible height'}."
    )
    report("keyframes")
    keyframes = select_keyframes(poses, recon.frame_times)
    edges = build_edges(keyframes.position)
    crossings = sum(edge["kind"] == "crossing" for edge in edges)
    message(
        f"Keyframes: selected {len(keyframes.frame_index)} keyframes and {crossings} crossing edges."
    )
    report("cloud")
    points = apply(floor.transform, recon.points)
    seen = (
        np.searchsorted(keyframes.frame_index, recon.point_frame)
        .clip(0, len(keyframes.frame_index) - 1)
        .astype(np.int32)
    )
    # Bounded chunks avoid an M-by-K allocation for real reconstructions.
    unknown = np.flatnonzero(recon.point_frame < 0)
    for offset in range(0, len(unknown), 2048):
        indices = unknown[offset : offset + 2048]
        distance = np.sum(
            (points[indices, None, :2] - keyframes.position[None, :, :2]) ** 2, axis=2
        )
        seen[indices] = np.argmin(distance, axis=1)
    # Room for every storey the walk reached: from under the lowest floor to over the highest ceiling.
    levels = keyframes.position[:, 2]
    cloud = prepare_cloud(
        points, recon.colors, seen, z_range=(float(levels.min()) - 1.9, float(levels.max()) + 4.4)
    )
    message(f"Cloud: retained {len(cloud[0])} of {len(points)} points after filtering.")
    report("write")
    result = write_map(
        out_dir, map_id, name, recon, floor, keyframes, edges, cloud, device, source.name
    )
    cameras: list[dict[str, int | float]] = []
    for i, frame_index in enumerate(keyframes.frame_index):
        intrinsics = recon.intrinsics[frame_index]
        width, height = 2 * intrinsics[0, 2], 2 * intrinsics[1, 2]
        if not np.isfinite(intrinsics).all() or width <= 0 or height <= 0:
            raise ValueError(f"Invalid centred intrinsics for keyframe {i}")
        cameras.append(
            {"id": i, "fx": float(intrinsics[0, 0] / width), "fy": float(intrinsics[1, 1] / height)}
        )
    (out_dir / "cameras.json").write_text(
        json.dumps({"keyframes": cameras}, indent=2, allow_nan=False) + "\n"
    )
    message(f"Write: wrote {len(cloud[0])} points and {len(cameras)} cameras to {out_dir}.")
    if embedder is not None:
        report("index")
        build_index(out_dir, embedder)
        message(f"Index: embedded {len(keyframes.frame_index)} keyframes with {embedder.name}.")
    report(stages[-1], True)
    return result
