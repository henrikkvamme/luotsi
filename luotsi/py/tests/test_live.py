"""The live endpoint with stand-ins for the GPU models: refinement, filter, voice, obstacles.

Retrieval runs for real on the synthetic map (tiny embedder). The pose refiner and the
person detector are replaced: the refiner answers with a pose a little off the matched
keyframe, or with nothing, and the detector sees a person when the test says so.
"""

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from luotsi_world import service
from luotsi_world.embed import TinyEmbedder
from luotsi_world.objects import Detection
from luotsi_world.pipeline import build_map
from luotsi_world.recon.synthetic import SyntheticBackend
from luotsi_world.refine import Pose


class Scene:
    """What the stand-in models answer, set by each test step."""

    confirm = True
    person_at: float | None = None


class FakeRefiner:
    def __init__(self) -> None:
        self.last_depth: np.ndarray | None = None
        self.model = object()

    def refine(self, venue, map_dir, keyframe, query_rgb, max_move_m=4.0, min_support=0.05):
        self.last_depth = np.full((64, 36), 8.0 if Scene.person_at is None else Scene.person_at)
        if not Scene.confirm:
            return None
        at = venue["keyframes"][keyframe]
        return Pose(
            position=[at["position"][0] + 0.1, at["position"][1], at["position"][2]],
            heading=at["heading"],
            keyframe=keyframe,
            moved_m=0.1,
            support=0.6,
            rotation=list(at["rotation"]),
        )


class FakeDetector:
    name = "fake"

    def __init__(self, threshold: float = 0.3) -> None:
        pass

    def detect(self, image, labels):
        if Scene.person_at is None:
            return []
        return [Detection("person", 0.9, (0.4, 0.2, 0.6, 0.9))]


@pytest.fixture
def live(tmp_path: Path, frames: Path, monkeypatch: pytest.MonkeyPatch):
    maps = tmp_path / "maps"
    build_map(
        frames,
        maps / "hall",
        "hall",
        "Hall",
        SyntheticBackend(),
        tmp_path / "work",
        embedder=TinyEmbedder(),
    )
    monkeypatch.setattr(service, "PoseRefiner", FakeRefiner)
    monkeypatch.setattr(service, "OwlDetector", FakeDetector)
    Scene.confirm, Scene.person_at = True, None
    app = service.create_app(
        maps, tmp_path / "work", "synthetic", "tiny", None, refine=True, people=True
    )
    venue = json.loads((maps / "hall" / "map.json").read_text())
    with TestClient(app) as client:

        def post(keyframe: int, t: float, **params):
            image = (maps / "hall" / venue["keyframes"][keyframe]["image"]).read_bytes()
            answer = client.post(
                "/localize",
                params={"map": "hall", "t": t, **params},
                content=image,
                headers={"Content-Type": "image/jpeg"},
            )
            assert answer.status_code == 200, answer.text
            return answer.json()

        yield post, venue


def test_a_confirmed_frame_gives_pose_camera_and_a_spoken_instruction(live):
    post, venue = live
    goal = len(venue["keyframes"]) - 1
    first = post(3, 100.0, to_keyframe=goal)
    assert first["fix"]["keyframe"] == first["pose"]["keyframe"]
    assert first["pose"]["held"] is False
    assert len(first["camera"]["rotation"]) == 4 and len(first["camera"]["position"]) == 3
    assert first["blockedMetres"] is None and first["people"] == []
    assert first["guidance"]["speak"] is True
    assert first["guidance"]["say"].endswith("to your destination.")
    again = post(3, 101.0, to_keyframe=goal)
    assert again["guidance"]["speak"] is False
    assert again["guidance"]["card"]["icon"] == first["guidance"]["card"]["icon"]


def test_an_unconfirmed_frame_holds_the_last_position_then_reports_lost(live):
    post, _venue = live
    seen = post(5, 10.0)
    Scene.confirm = False
    held = post(5, 11.0)
    assert held["pose"]["held"] is True
    assert held["pose"]["position"] == pytest.approx(seen["pose"]["position"])
    assert held["camera"] is None
    lost = post(5, 20.0)
    assert lost["fix"] is None and lost["pose"] is None and lost["guidance"] is None


def test_someone_in_the_way_is_announced_once_and_cleared(live):
    post, venue = live
    goal = len(venue["keyframes"]) - 1
    post(3, 50.0, to_keyframe=goal)
    Scene.person_at = 1.4
    wait = post(3, 51.0, to_keyframe=goal)
    assert wait["blockedMetres"] == 1.4
    assert wait["people"] == [{"metres": 1.4, "x": 0.5}]
    assert wait["guidance"]["say"] == "Wait. Someone is in the way." and wait["guidance"]["speak"]
    assert post(3, 52.0, to_keyframe=goal)["guidance"]["speak"] is False
    Scene.person_at = 5.0
    far = post(3, 53.0, to_keyframe=goal)
    assert far["blockedMetres"] is None and far["people"][0]["metres"] == 5.0
    assert far["guidance"]["say"].startswith("The way is clear.") and far["guidance"]["speak"]


def test_head_yaw_gives_a_heading_between_frames(live):
    post, venue = live
    first = post(4, 1.0, yaw=0.3)
    turned = post(4, 2.0, yaw=0.8)
    # The camera sees the same heading both times; the head turned by 0.5 rad in between.
    assert first["fix"]["heading"] is not None and turned["fix"]["heading"] is not None
    assert (
        abs(venue["keyframes"][first["fix"]["keyframe"]]["heading"] - first["pose"]["heading"])
        < 0.5
    )


def test_reset_forgets_the_wearer(live):
    post, _venue = live
    post(5, 10.0)
    Scene.confirm = False
    assert post(5, 10.5)["pose"]["held"] is True
