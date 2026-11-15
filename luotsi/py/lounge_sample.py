# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "fast-simplification"]
# ///
"""Build public/maps/lounge from the Stanford lounge RGB-D scan (Zhou and Koltun, via Open3D).

This stands in for the mapping microservice until the glasses pipeline runs. It does the
same last steps a real pipeline does: colour each mesh vertex from the camera frames,
record the first keyframe that saw it, put everything in the floor frame, and write the
map directory with luotsi_map.write_map().

Input: a folder with lounge.ply, lounge_trajectory.log and color/ and depth/ PNGs from
https://github.com/isl-org/open3d_downloads/releases/download/20220301-data/LoungeRGBDImages.zip
(every 10th frame is enough).

    uv run py/lounge_sample.py <input dir> public/maps/lounge
"""

from __future__ import annotations

import sys
from pathlib import Path

import fast_simplification
import numpy as np
from PIL import Image

from luotsi_map import Keyframe, Place, write_map

FX = FY = 525.0
CX, CY = 319.5, 239.5
FRAME_STEP = 10
TARGET_FACES = 700_000
SECONDS_PER_FRAME = 1 / 30


def read_mesh(path: Path) -> tuple[np.ndarray, np.ndarray]:
    data = path.read_bytes()
    end = data.index(b"end_header\n") + len(b"end_header\n")
    header = data[:end].decode()
    vertices = int(header.split("element vertex ")[1].split()[0])
    faces = int(header.split("element face ")[1].split()[0])
    points = np.frombuffer(data, "<f4", vertices * 3, end).reshape(-1, 3).astype(np.float64)
    records = np.frombuffer(data, np.dtype([("n", "u1"), ("i", "<i4", 3)]), faces, end + vertices * 12)
    if not np.all(records["n"] == 3):
        raise SystemExit("lounge.ply has faces that are not triangles")
    return points, records["i"].astype(np.int64)


def read_trajectory(path: Path) -> np.ndarray:
    rows = [line.split() for line in path.read_text().splitlines() if line.strip()]
    matrices = [np.array(rows[index + 1 : index + 5], dtype=np.float64) for index in range(0, len(rows), 5)]
    return np.stack(matrices)


def colour_vertices(vertices: np.ndarray, poses: np.ndarray, colour_files: list[Path], depth_files: list[Path]):
    total = np.zeros((len(vertices), 3))
    weight = np.zeros(len(vertices))
    first = np.full(len(vertices), -1, np.int64)
    for frame, (pose, colour_file, depth_file) in enumerate(zip(poses, colour_files, depth_files, strict=True)):
        rotation, centre = pose[:3, :3], pose[:3, 3]
        camera = (vertices - centre) @ rotation
        z = camera[:, 2]
        front = z > 0.2
        u = np.full(len(vertices), -1, np.int64)
        v = np.full(len(vertices), -1, np.int64)
        u[front] = np.round(camera[front, 0] / z[front] * FX + CX).astype(np.int64)
        v[front] = np.round(camera[front, 1] / z[front] * FY + CY).astype(np.int64)
        inside = front & (u >= 0) & (u < 640) & (v >= 0) & (v < 480)
        depth = np.asarray(Image.open(depth_file), dtype=np.float64) / 1000
        rgb = np.asarray(Image.open(colour_file).convert("RGB"), dtype=np.float64)
        index = np.flatnonzero(inside)
        measured = depth[v[index], u[index]]
        visible = index[(measured > 0) & (np.abs(measured - z[index]) < 0.04)]
        w = 1 / np.maximum(z[visible], 0.5) ** 2
        total[visible] += rgb[v[visible], u[visible]] * w[:, None]
        weight[visible] += w
        unseen = visible[first[visible] < 0]
        first[unseen] = frame
    seen = weight > 0
    colours = np.zeros((len(vertices), 3))
    colours[seen] = total[seen] / weight[seen, None]
    return colours, first, seen


def floor_frame(vertices: np.ndarray, poses: np.ndarray) -> np.ndarray:
    up = -poses[:, :3, 1].mean(axis=0)
    up /= np.linalg.norm(up)
    axis = np.cross(up, [0.0, 0.0, 1.0])
    sin, cos = np.linalg.norm(axis), float(up @ [0.0, 0.0, 1.0])
    k = axis / sin if sin > 1e-9 else np.zeros(3)
    skew = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    tilt = np.eye(3) + sin * skew + (1 - cos) * skew @ skew
    level = vertices @ tilt.T
    xy = level[:, :2] - level[:, :2].mean(axis=0)
    _, vectors = np.linalg.eigh(xy.T @ xy)
    yaw = np.eye(3)
    yaw[:2, :2] = vectors.T[::-1]
    if np.linalg.det(yaw) < 0:
        yaw[1] *= -1
    rotation = yaw @ tilt
    moved = vertices @ rotation.T
    offset = np.array([*np.percentile(moved[:, :2], 0.5, axis=0), np.percentile(moved[:, 2], 1.0)])
    transform = np.eye(4)
    transform[:3, :3] = rotation
    transform[:3, 3] = -offset
    return transform


def main(source: Path, target: Path) -> None:
    vertices, faces = read_mesh(source / "lounge.ply")
    reduction = max(0.0, 1 - TARGET_FACES / len(faces))
    vertices, faces = fast_simplification.simplify(vertices.astype(np.float32), faces.astype(np.int32), reduction)
    vertices = vertices.astype(np.float64)
    poses = read_trajectory(source / "lounge_trajectory.log")[::FRAME_STEP]
    colour_files = sorted((source / "color").glob("*.png"))
    depth_files = sorted((source / "depth").glob("*.png"))
    count = min(len(poses), len(colour_files), len(depth_files))
    poses, colour_files, depth_files = poses[:count], colour_files[:count], depth_files[:count]
    print(f"{len(vertices)} vertices, {len(faces)} faces, {count} keyframes")

    colours, first, seen = colour_vertices(vertices, poses, colour_files, depth_files)
    print(f"{seen.mean():.1%} of vertices seen by a keyframe")
    keep = seen
    remap = np.cumsum(keep) - 1
    faces = faces[keep[faces].all(axis=1)]
    faces = remap[faces]
    vertices, colours, first = vertices[keep], colours[keep], first[keep]

    transform = floor_frame(vertices, poses)
    rotation, offset = transform[:3, :3], transform[:3, 3]
    vertices = vertices @ rotation.T + offset

    images = target / "keyframes"
    images.mkdir(parents=True, exist_ok=True)
    keyframes = []
    for index, (pose, colour_file) in enumerate(zip(poses, colour_files, strict=True)):
        name = f"keyframes/{index:04d}.jpg"
        Image.open(colour_file).convert("RGB").save(target / name, quality=70, optimize=True, progressive=True)
        keyframes.append(
            Keyframe(
                position=rotation @ pose[:3, 3] + offset,
                rotation=rotation @ pose[:3, :3],
                t=index * FRAME_STEP * SECONDS_PER_FRAME,
                image=name,
            )
        )

    places = [
        Place("entrance", "Entrance", 0, hazards=["door"], signs=["Notice board"]),
        Place("plant", "Yellow plant pot", 60),
        Place("red-bull", "Red Bull", 170, hazards=["narrow passage"], signs=["Red Bull fridge"]),
        Place("notice-board", "Hackday poster", 240, signs=["hackday"]),
        Place("palm-corner", "Palm corner", 280),
    ]
    write_map(
        target,
        map_id="lounge",
        name="Stanford lounge",
        vertices=vertices,
        faces=faces,
        colours=np.clip(colours, 0, 255),
        first_keyframe=first.astype(np.float32),
        keyframes=keyframes,
        places=places,
        source={
            "device": "PrimeSense RGB-D (stand-in for the glasses)",
            "reconstruction": "Zhou and Koltun lounge mesh, coloured by luotsi py/lounge_sample.py",
            "walk": "Stanford lounge sequence, every 10th frame",
        },
    )
    print(f"wrote {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
