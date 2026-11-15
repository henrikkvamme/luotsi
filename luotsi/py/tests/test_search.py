"""Venue search with a toy image-text model: colour names against flat-colour keyframes."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from luotsi_world.embed import TinyEmbedder
from luotsi_world.pipeline import build_map
from luotsi_world.recon.synthetic import SyntheticBackend, make_synthetic_frames
from luotsi_world.search import VenueSearch, build_search_index, crop_boxes

COLOURS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255)}


class ColourEmbedder:
    """Images embed as their mean colour, texts as the colour they name."""

    name = "colour"

    def embed_images(self, images: list[np.ndarray]) -> np.ndarray:
        rows = np.array([image.reshape(-1, 3).mean(axis=0) for image in images], dtype=np.float32)
        return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-6)

    def embed_text(self, texts: list[str]) -> np.ndarray:
        rows = np.array(
            [
                next((rgb for name, rgb in COLOURS.items() if name in text), (1, 1, 1))
                for text in texts
            ],
            dtype=np.float32,
        )
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


@pytest.fixture
def painted_map(tmp_path: Path) -> Path:
    frames = tmp_path / "frames"
    make_synthetic_frames(frames, 160)
    out = tmp_path / "map"
    build_map(
        frames,
        out,
        "synth",
        "Synthetic",
        SyntheticBackend(),
        tmp_path / "work",
        embedder=TinyEmbedder(),
    )
    venue = json.loads((out / "map.json").read_text())
    for keyframe in venue["keyframes"]:
        image = np.full((240, 320, 3), 128, dtype=np.uint8)
        if keyframe["id"] == 5:
            image[:96, :128] = (0, 0, 255)  # BGR red in the top-left crop of the 3 x 3 grid
        if keyframe["id"] == 30:
            image[:, :] = (0, 255, 0)
        cv2.imwrite(str(out / keyframe["image"]), image)
    return out


def test_crop_boxes_cover_the_frame():
    boxes = crop_boxes()
    assert len(boxes) == 14
    assert boxes[0] == (0.0, 0.0, 1.0, 1.0)
    assert max(box[2] for box in boxes) == pytest.approx(1.0)


def test_find_returns_the_keyframe_and_the_crop(painted_map: Path):
    embedder = ColourEmbedder()
    assert build_search_index(painted_map, embedder) % 14 == 0
    search = VenueSearch(painted_map, embedder)
    red = search.find("something red", top=1)[0]
    assert red.seen_from == 5
    assert red.box == pytest.approx((0.0, 0.0, 0.4, 0.4))
    green = search.find("a green wall", top=1)[0]
    assert green.seen_from == 30
    assert 0 <= green.keyframe < len(search.keyframes)


def test_hits_are_spread_out(painted_map: Path):
    embedder = ColourEmbedder()
    build_search_index(painted_map, embedder)
    hits = VenueSearch(painted_map, embedder).find("something red", top=3)
    placed = [np.array(hit.position[:2]) for hit in hits if hit.position is not None]
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            assert np.linalg.norm(a - b) >= 2.0


def test_index_from_another_model_is_refused(painted_map: Path):
    build_search_index(painted_map, ColourEmbedder())
    other = ColourEmbedder()
    other.name = "other"
    with pytest.raises(ValueError, match="rebuild"):
        VenueSearch(painted_map, other)
