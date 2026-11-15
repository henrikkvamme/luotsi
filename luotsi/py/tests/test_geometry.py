import math
from dataclasses import replace

import cv2
import numpy as np
import pytest

from luotsi_world import floor as floor_module
from luotsi_world.floor import apply, apply_pose, fit_floor
from luotsi_world.graph import build_edges, hop_metres, route
from luotsi_world.keyframes import quaternion_to_rotation, rotation_to_quaternion, select_keyframes
from luotsi_world.recon.base import Reconstruction


def test_quaternion_roundtrip() -> None:
    rng = np.random.default_rng(4)
    vectors = [
        np.zeros(3),
        np.array([np.pi, 0, 0]),
        np.array([0, np.pi, 0]),
        np.array([0, 0, np.pi]),
    ]
    vectors.extend(rng.normal(size=(100, 3)))
    for vector in vectors:
        rotation = cv2.Rodrigues(np.asarray(vector, dtype=np.float64))[0]
        q = rotation_to_quaternion(rotation)
        assert q[3] >= 0
        np.testing.assert_allclose(quaternion_to_rotation(q), rotation, atol=1e-12)
    with pytest.raises(ValueError):
        quaternion_to_rotation(np.zeros(4))


def test_headings() -> None:
    poses = np.repeat(np.eye(4)[None], 2, axis=0)
    poses[0, :3, :3] = np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]])
    poses[1, :3, :3] = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    k = select_keyframes(poses, np.array([0.0, 1.0]))
    np.testing.assert_allclose(k.heading, [0, np.pi / 2])


def test_synthetic_floor(recon: Reconstruction) -> None:
    floor = fit_floor(recon)
    poses = apply_pose(floor.transform, recon.c2w)
    points = apply(floor.transform, recon.points)
    np.testing.assert_allclose(poses[:, 2, 3], 1.6, atol=0.03)
    np.testing.assert_allclose(points[: 57 * 37, 2], 0, atol=0.03)
    np.testing.assert_allclose(np.ptp(points[:, :2], axis=0), [14, 9], rtol=0.03)
    np.testing.assert_allclose(
        poses[:, :3, :3] @ poses[:, :3, :3].transpose(0, 2, 1),
        np.repeat(np.eye(3)[None], len(poses), axis=0),
        atol=1e-12,
    )
    np.testing.assert_allclose(poses[:, :2, 3].min(axis=0), [2, 2], atol=1e-10)
    assert 0 < floor.inlier_ratio <= 1
    assert floor.plausible
    metric = fit_floor(replace(recon, metric=True))
    assert metric.scale == 1
    assert not metric.plausible
    assert metric.camera_height < 1.0


def test_floor_subsamples_ransac_but_refits_all_inliers(
    recon: Reconstruction, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert floor_module.RANSAC_MAX_POINTS == 60_000
    monkeypatch.setattr(floor_module, "RANSAC_MAX_POINTS", 64)
    rng = np.random.default_rng(0)
    draws: list[tuple[int, int]] = []
    covariances: list[np.ndarray] = []
    svd = np.linalg.svd

    class Sampler:
        def choice(self, a: int, size: int, replace: bool) -> np.ndarray:
            draws.append((a, size))
            return rng.choice(a, size, replace=replace)

    def record_svd(a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        covariances.append(a.copy())
        return svd(a)

    monkeypatch.setattr(floor_module.np.random, "default_rng", lambda seed: Sampler())
    monkeypatch.setattr(floor_module.np.linalg, "svd", record_svd)
    fitted = fit_floor(recon)
    assert draws[0][0] > 64 and draws[0][1] == 64
    assert draws[1:] == [(64, 3)] * 500
    points = apply(fitted.transform, recon.points)
    inliers = recon.points[np.abs(points[:, 2]) < 0.01].astype(np.float64)
    centred = inliers - inliers.mean(axis=0)
    np.testing.assert_allclose(covariances[0], centred.T @ centred, atol=1e-6)
    assert fitted.plausible
    assert fitted.inlier_ratio * 64 == round(fitted.inlier_ratio * 64)


def test_metric_height_plausibility(recon: Reconstruction) -> None:
    aligned = fit_floor(recon)
    metric = replace(
        recon,
        c2w=apply_pose(aligned.transform, recon.c2w),
        points=apply(aligned.transform, recon.points),
        metric=True,
    )
    for height, plausible in [(0.8, False), (1.6, True), (2.5, False)]:
        poses = metric.c2w.copy()
        poses[:, 2, 3] = height
        result = fit_floor(replace(metric, c2w=poses))
        assert result.scale == 1.0
        assert result.plausible is plausible
        assert result.camera_height == pytest.approx(height, abs=0.01)


def test_spacing_and_last_frame() -> None:
    poses = np.repeat(np.eye(4)[None], 8, axis=0)
    poses[:, 0, 3] = np.arange(8) * 0.1
    k = select_keyframes(poses, np.arange(8))
    assert k.frame_index.tolist() == [0, 5, 7]
    poses[-1, 0, 3] = 0.55
    assert select_keyframes(poses, np.arange(8)).frame_index.tolist() == [0, 5]
    # Heading wrap is a small turn, not almost 2pi.
    for i, theta in enumerate([math.pi - 0.1, -math.pi + 0.1]):
        poses[i, :3, 2] = [math.cos(theta), math.sin(theta), 0]
    assert select_keyframes(poses[:2], np.arange(2)).frame_index.tolist() == [0]


def test_synthetic_graph(recon: Reconstruction) -> None:
    k = select_keyframes(apply_pose(fit_floor(recon).transform, recon.c2w), recon.frame_times)
    edges = build_edges(k.position)
    walk = [e for e in edges if e["kind"] == "walk"]
    crossings = [e for e in edges if e["kind"] == "crossing"]
    assert len(walk) == len(k.position) - 1
    assert len(crossings) == 1
    for i, edge in enumerate(walk):
        assert (edge["from"], edge["to"]) == (i, i + 1)
        assert edge["metres"] == round(
            float(np.linalg.norm(k.position[i + 1, :2] - k.position[i, :2])), 3
        )
    edge = crossings[0]
    assert route(edges, len(k.position), edge["from"], edge["to"]) == [edge["from"], edge["to"]]
    assert np.isfinite(hop_metres(edges, len(k.position), 0)).all()
    assert route([], 2, 0, 1) == []
    assert route([], 2, 0, 0) == [0]


def test_a_known_up_direction_overrides_a_tilted_plane(recon: Reconstruction) -> None:
    aligned = fit_floor(recon)
    true_up = aligned.transform[2, :3] / np.linalg.norm(aligned.transform[2, :3])
    hinted = fit_floor(recon, up_hint=true_up)
    assert hinted.camera_height == pytest.approx(1.6, abs=0.05)
    normal = hinted.transform[2, :3] / np.linalg.norm(hinted.transform[2, :3])
    assert normal @ true_up > 0.9999
