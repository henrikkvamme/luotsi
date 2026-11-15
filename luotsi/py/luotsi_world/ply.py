"""Compact binary PLY IO for metre-scale floor clouds and first-seen keyframes."""

from pathlib import Path

import numpy as np

VERTEX = np.dtype(
    [
        ("x", "<f4"),
        ("y", "<f4"),
        ("z", "<f4"),
        ("red", "u1"),
        ("green", "u1"),
        ("blue", "u1"),
        ("keyframe", "<u4"),
    ]
)


def prepare_cloud(
    points_floor: np.ndarray,
    colors: np.ndarray,
    point_keyframe: np.ndarray,
    voxel_m: float = 0.04,
    max_points: int = 1_500_000,
    z_range: tuple[float, float] = (-0.3, 6.0),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Filter floor points (metres), retaining the earliest seen point in each voxel."""
    if voxel_m <= 0 or max_points < 0:
        raise ValueError("Invalid cloud limits")
    p = np.asarray(points_floor)
    mask = np.isfinite(p).all(axis=1) & (p[:, 2] >= z_range[0]) & (p[:, 2] <= z_range[1])
    p, c, k = p[mask], np.asarray(colors)[mask], np.asarray(point_keyframe)[mask]
    if not len(p):
        return p, c, k
    low, high = np.percentile(p[:, :2], [0.5, 99.5], axis=0)
    mask = ((p[:, :2] >= low) & (p[:, :2] <= high)).all(axis=1)
    p, c, k = p[mask], c[mask], k[mask]
    order = np.argsort(k, kind="stable")
    voxels = np.ascontiguousarray(np.floor(p[order] / voxel_m).astype(np.int64))
    # Packed bytes avoid overflow from multiplying large integer voxel coordinates.
    packed = voxels.view(np.dtype((np.void, voxels.dtype.itemsize * 3))).ravel()
    _, first = np.unique(packed, return_index=True)
    indices = order[first]
    if len(indices) > max_points:
        indices = np.random.default_rng(0).choice(indices, max_points, replace=False)
    return p[indices], c[indices], k[indices]


def write_ply(path: Path, points: np.ndarray, colors: np.ndarray, keyframe: np.ndarray) -> None:
    """Write little-endian xyz float32 metres, RGB uint8 and keyframe uint32."""
    vertices = np.empty(len(points), dtype=VERTEX)
    for i, name in enumerate(("x", "y", "z")):
        vertices[name] = points[:, i]
    for i, name in enumerate(("red", "green", "blue")):
        vertices[name] = colors[:, i]
    vertices["keyframe"] = keyframe
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        + f"element vertex {len(points)}\n"
        + "property float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nproperty uint keyframe\nend_header\n"
    )
    with path.open("wb") as stream:
        stream.write(header.encode("ascii"))
        stream.write(vertices.tobytes())


def read_ply(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read the package's binary vertex-only PLY layout."""
    with path.open("rb") as stream:
        header: list[str] = []
        while True:
            line = stream.readline()
            if not line or len(header) > 32:
                raise ValueError("Invalid PLY header")
            header.append(line.decode("ascii").strip())
            if header[-1] == "end_header":
                break
        if header[:2] != ["ply", "format binary_little_endian 1.0"]:
            raise ValueError("Unsupported PLY layout")
        count = int(next(line.split()[-1] for line in header if line.startswith("element vertex ")))
        raw = stream.read()
        if len(raw) != count * VERTEX.itemsize:
            raise ValueError("PLY vertex size mismatch")
        vertices = np.frombuffer(raw, dtype=VERTEX)
    return (
        np.column_stack([vertices[n] for n in ("x", "y", "z")]),
        np.column_stack([vertices[n] for n in ("red", "green", "blue")]),
        vertices["keyframe"].copy(),
    )
