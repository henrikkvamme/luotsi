import numpy as np

from luotsi_world.embed import TinyEmbedder
from luotsi_world.localize import Localizer


class ToyEmbedder:
    name = "toy"

    def embed(self, images: list[np.ndarray]) -> np.ndarray:
        return np.asarray(images, dtype=np.float32)


def test_tiny_normalised() -> None:
    images = [np.zeros((10, 20, 3), dtype=np.uint8), np.full((20, 30, 3), 127, dtype=np.uint8)]
    descriptors = TinyEmbedder().embed(images)
    assert descriptors.shape == (2, 320)
    assert descriptors.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(descriptors, axis=1), 1, atol=1e-6)
    assert TinyEmbedder().embed([]).shape == (0, 320)


def assert_keyframe(localizer: Localizer, image: np.ndarray, t: float, expected: int) -> None:
    fix = localizer.locate(image, t)
    assert fix is not None
    assert fix["keyframe"] == expected


def test_continuity_jump_and_lost() -> None:
    data = {
        "id": "toy",
        "keyframes": [{} for _ in range(6)],
        "edges": [{"from": i, "to": i + 1, "metres": 1} for i in range(5)],
    }
    loc = Localizer(data, np.eye(6), ToyEmbedder(), window_m=1.1)
    assert_keyframe(loc, np.array([1, 0, 0, 0, 0, 0]), 1, 0)
    assert_keyframe(loc, np.array([0.7, 0.9, 0, 0, 0, 0]), 2, 1)
    outlier = np.array([0, 0.7, 0, 0, 0, 0.99])
    assert_keyframe(loc, outlier, 3, 1)
    assert_keyframe(loc, np.array([0, 1, 0, 0, 0, 0]), 4, 1)
    assert_keyframe(loc, outlier, 5, 1)
    assert_keyframe(loc, outlier, 6, 1)
    fix = loc.locate(outlier, 7)
    assert fix == {
        "mapId": "toy",
        "keyframe": 5,
        "similarity": float(np.float32(0.99)),
        "heading": None,
        "t": 7.0,
    }
    for t in range(5):
        assert loc.locate(np.zeros(6), 8 + t) is None
    assert loc.last is None
    assert_keyframe(loc, np.array([1, 0, 0, 0, 0, 0]), 20, 0)
    loc.reset()
    assert loc.last is None and loc.outliers == 0 and loc.lost == 0
