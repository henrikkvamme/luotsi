from pathlib import Path

import cv2
import numpy as np
import pytest

from luotsi_world.frames import extract_frames, list_frames
from luotsi_world.ply import prepare_cloud, read_ply, write_ply


def test_ply_roundtrip(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    points = rng.normal(size=(40, 3)).astype(np.float32)
    colors = rng.integers(0, 256, (40, 3), dtype=np.uint8)
    keys = np.arange(40, dtype=np.uint32)
    path = tmp_path / "test.ply"
    write_ply(path, points, colors, keys)
    for actual, expected in zip(read_ply(path), (points, colors, keys), strict=True):
        np.testing.assert_array_equal(actual, expected)
    assert b"format binary_little_endian 1.0" in path.read_bytes()


def test_cloud_filter() -> None:
    p = np.array(
        [
            [0, 0, 0],
            [1, 1, 1],
            [0.011, 0.01, 0],
            [0.01, 0.01, 0],
            [0.5, 0.5, 0],
            [np.nan, 0, 0],
            [0, 0, 7],
            [0, 0, -1],
        ],
        dtype=float,
    )
    colors = np.arange(24, dtype=np.uint8).reshape(8, 3)
    keys = np.array([2, 4, 5, 1, 3, 0, 0, 0])
    points, c, k = prepare_cloud(p, colors, keys)
    assert 5 not in k and 1 in k
    assert np.isfinite(points).all() and np.all(points[:, 2] <= 6)
    np.testing.assert_array_equal(c[np.flatnonzero(k == 1)[0]], colors[3])
    a = prepare_cloud(p, colors, keys, max_points=1)
    b = prepare_cloud(p, colors, keys, max_points=1)
    assert len(a[0]) == 1
    np.testing.assert_array_equal(a[0], b[0])
    assert len(prepare_cloud(np.empty((0, 3)), np.empty((0, 3)), np.empty(0))[0]) == 0


def test_list_frames(frames: Path, tmp_path: Path) -> None:
    paths, times = list_frames(frames, 3)
    assert len(paths) == 160
    np.testing.assert_allclose(times, np.arange(160) / 3)
    for name in ["b.png", "a.jpg"]:
        cv2.imwrite(str(tmp_path / name), np.zeros((10, 10, 3), dtype=np.uint8))
    (tmp_path / "times.txt").write_text("0.2\n1.1\n")
    paths, times = list_frames(tmp_path, 3)
    assert [p.name for p in paths] == ["a.jpg", "b.png"]
    np.testing.assert_allclose(times, [0.2, 1.1])
    (tmp_path / "times.txt").write_text("1\n")
    with pytest.raises(ValueError):
        list_frames(tmp_path, 3)


def test_extract_frames(tmp_path: Path) -> None:
    video = tmp_path / "test.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter.fourcc(*"MJPG"), 6, (96, 64))
    assert writer.isOpened()
    sharp = np.zeros((64, 96, 3), dtype=np.uint8)
    sharp[:, ::4] = 255
    for i in range(12):
        writer.write(sharp if i % 3 == 1 else np.full_like(sharp, 100))
    writer.release()
    paths, times = extract_frames(video, tmp_path / "frames", fps=2, max_side=48)
    assert len(paths) == 4
    np.testing.assert_allclose(times, np.array([1, 4, 7, 10]) / 6)
    image = cv2.imread(str(paths[0]))
    assert image is not None
    assert image.shape[:2] == (32, 48)
    with pytest.raises(ValueError):
        extract_frames(tmp_path / "absent.avi", tmp_path / "absent")
