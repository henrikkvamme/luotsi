"""Placing a query on the map from model poses, with made-up poses in a made-up model frame."""

import numpy as np
import pytest

from luotsi_world.refine import place
from tests.test_imu import rotation


def pose(yaw: float, position: list[float]) -> np.ndarray:
    out = np.eye(4)
    out[:3, :3] = rotation(np.array([0.0, 0.0, 1.0]), yaw)
    out[:3, 3] = position
    return out


def into_model_frame(map_poses: list[np.ndarray], scale: float) -> np.ndarray:
    """The same cameras as a model would report them: another origin, axes and scale."""
    change = pose(1.1, [3.0, -2.0, 0.5])
    change[:3, :3] = rotation(np.array([0.3, 1.0, 0.2]), 0.8)
    out = []
    for item in map_poses:
        moved = change @ item
        moved[:3, 3] *= scale
        out.append(moved)
    return np.stack(out)


@pytest.mark.parametrize("scale", [1.0, 0.4])
def test_query_lands_where_it_stands(scale: float):
    anchors = [pose(0.2, [5.0, 3.0, 1.6]), pose(0.3, [4.0, 2.8, 1.6]), pose(0.1, [6.0, 3.3, 1.6])]
    query = pose(0.9, [5.4, 3.5, 1.55])
    placed = place(into_model_frame([*anchors, query], scale), anchors)
    assert placed[:3, 3] == pytest.approx(query[:3, 3], abs=1e-6)
    assert placed[:3, :3] == pytest.approx(query[:3, :3], abs=1e-6)


def test_one_anchor_trusts_a_metric_model_and_refuses_another():
    anchor = pose(0.0, [1.0, 1.0, 1.6])
    query = pose(0.5, [1.5, 1.2, 1.6])
    model = into_model_frame([anchor, query], 1.0)
    assert place(model, [anchor])[:3, 3] == pytest.approx(query[:3, 3], abs=1e-6)
    with pytest.raises(ValueError, match="stand apart"):
        place(model, [anchor], metric=False)


def test_support_is_high_for_the_same_view_and_low_for_a_wrong_pose():
    from luotsi_world.refine import support

    k = np.array([[300.0, 0.0, 160.0], [0.0, 300.0, 120.0], [0.0, 0.0, 1.0]])
    wall = np.full((240, 320), 4.0)
    here = np.eye(4)
    assert support(wall, k, here, wall, k, here) > 0.95
    nudged = np.eye(4)
    nudged[0, 3] = 0.3
    assert support(wall, k, nudged, wall, k, here) > 0.8
    away = np.eye(4)
    away[2, 3] = 2.5
    assert support(wall, k, away, wall, k, here) < 0.05
    behind = np.eye(4)
    behind[:3, :3] = rotation(np.array([0.0, 1.0, 0.0]), np.pi)
    assert support(wall, k, behind, wall, k, here) == 0.0
