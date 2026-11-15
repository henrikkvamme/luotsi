import json
from copy import deepcopy
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from luotsi_world.cli import main
from luotsi_world.embed import TinyEmbedder, load_index
from luotsi_world.mapdir import load_map, set_places, validate_map
from luotsi_world.pipeline import build_map
from luotsi_world.ply import read_ply
from luotsi_world.recon.base import Reconstruction
from luotsi_world.recon.synthetic import SyntheticBackend
from luotsi_world.types import Place, VenueMap


class VaryingIntrinsicsBackend(SyntheticBackend):
    def reconstruct(
        self, frame_paths: list[Path], frame_times: np.ndarray, work_dir: Path
    ) -> Reconstruction:
        recon = super().reconstruct(frame_paths, frame_times, work_dir)
        frame_index = np.arange(len(frame_paths))
        recon.intrinsics[:, 0, 0] += frame_index
        recon.intrinsics[:, 1, 1] += 2 * frame_index
        return recon


@pytest.fixture
def built(
    frames: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[Path, VenueMap]:
    out = tmp_path / "map"
    stages: list[tuple[str, float]] = []
    messages: list[str] = []
    data = build_map(
        frames,
        out,
        "synth",
        "Synthetic hall",
        VaryingIntrinsicsBackend(),
        tmp_path / "work",
        embedder=TinyEmbedder(),
        on_stage=lambda name, fraction: stages.append((name, fraction)),
        log=messages.append,
    )
    assert capsys.readouterr().out == ""
    assert len(messages) == 7
    assert messages[0] == f"Frames: kept 160 frames from {frames.name}."
    assert "camera height 1.60 m" in messages[2] and "inlier ratio" in messages[2]
    assert f"{len(data['keyframes'])} keyframes and 1 crossing edges" in messages[3]
    assert f"wrote {data['cloud']['points']} points" in messages[5]
    assert [name for name, _ in stages] == [
        "frames",
        "reconstruct",
        "floor",
        "keyframes",
        "cloud",
        "write",
        "index",
        "index",
    ]
    assert stages[-1][1] == 1
    assert all(a[1] <= b[1] for a, b in pairwise(stages))
    with np.load(tmp_path / "work/recon.npz") as saved:
        assert saved["c2w"].shape == (160, 4, 4)
        assert saved["times"].shape == (160,)
    return out, data


def test_camera_metadata(built: tuple[Path, VenueMap]) -> None:
    out, data = built
    cameras = json.loads((out / "cameras.json").read_text())["keyframes"]
    assert len(cameras) == len(data["keyframes"])
    for camera, keyframe in zip(cameras, data["keyframes"], strict=True):
        frame = round(keyframe["t"] * 3)
        assert camera == {
            "id": keyframe["id"],
            "fx": (120 + frame) / 160,
            "fy": (120 + 2 * frame) / 120,
        }
    assert cameras[-1]["fx"] != cameras[0]["fx"]


def test_pipeline_rebuild_and_bounds(
    built: tuple[Path, VenueMap], frames: Path, tmp_path: Path
) -> None:
    out, data = built
    assert validate_map(data) == []
    points, colors, keys = read_ply(out / "cloud.ply")
    bounds = data["bounds"]
    outside = ((points < bounds["min"]) | (points > bounds["max"])).any(axis=1)
    assert outside.mean() <= 0.05
    assert len(points) == data["cloud"]["points"] == len(colors) == len(keys)
    assert keys.min() >= 0 and keys.max() < len(data["keyframes"])
    embeddings, name = load_index(out)
    assert name == "tiny" and embeddings.shape == (len(data["keyframes"]), 320)
    places = [
        {
            "id": "stage",
            "label": "Main stage",
            "keyframe": 2,
            "hazards": ["door"],
            "signs": ["Stage"],
        }
    ]
    set_places(out, places)
    data = load_map(out)
    data["hazards"] = [{"hazard": "stairs", "keyframe": 1}, {"hazard": "step", "keyframe": 10000}]
    (out / "map.json").write_text(json.dumps(data))
    result = build_map(frames, out, "synth", "Rebuilt", SyntheticBackend(), tmp_path / "rebuild")
    assert result["places"] == places
    assert result["hazards"] == [{"hazard": "stairs", "keyframe": 1}]


def test_validation_and_places(built: tuple[Path, VenueMap]) -> None:
    out, data = built
    place: Place = {"id": "stage", "label": "Stage", "keyframe": 1, "hazards": [], "signs": []}
    for patch in [
        {"id": "../bad"},
        {"label": ""},
        {"label": "x" * 41},
        {"keyframe": 9999},
        {"hazards": ["fire"]},
    ]:
        with pytest.raises(ValueError):
            set_places(out, [{**place, **patch}])
        assert load_map(out)["places"] == []
    with pytest.raises(ValueError, match="twice"):
        set_places(out, [place, place])
    bad = deepcopy(data)
    bad["places"] = [place]
    bad["edges"] = []
    assert any("unreachable" in p for p in validate_map(bad))
    bad = deepcopy(data)
    bad["edges"][0]["to"] = 10000
    assert any("missing" in p for p in validate_map(bad))
    bad = deepcopy(data)
    bad["keyframes"][0]["id"] = 42
    assert any("expected 0" in p for p in validate_map(bad))
    bad = deepcopy(data)
    bad["keyframes"][0]["position"][0] = float("nan")
    assert validate_map(bad)
    bad = deepcopy(data)
    bad["edges"][0]["metres"] = float("nan")
    assert any("non-finite" in problem for problem in validate_map(bad))


def test_cli_build_prints_stage_summaries(
    frames: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "cli-map"
    assert (
        main(
            [
                "build",
                str(frames),
                "--id",
                "synth",
                "--backend",
                "synthetic",
                "--embedder",
                "none",
                "--out",
                str(out),
                "--work",
                str(tmp_path / "cli-work"),
            ]
        )
        == 0
    )
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 7
    assert lines[0].startswith("Frames: kept 160 frames")
    assert "camera height" in lines[2] and "inlier ratio" in lines[2]
    assert "crossing edges" in lines[3]
    assert lines[-1].startswith("ok synth:")
    assert (out / "cameras.json").exists()


def test_cli(
    built: tuple[Path, VenueMap], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, data = built
    assert main(["check", str(out)]) == 0
    assert "ok synth" in capsys.readouterr().out
    assert main(["localize", str(out), str(out / "keyframes/0000.jpg")]) == 0
    assert '"keyframe": 0' in capsys.readouterr().out
    data["id"] = "BAD"
    (out / "map.json").write_text(json.dumps(data))
    assert main(["check", str(out)]) == 1
    assert main(["build", str(out), "--id", "../bad", "--backend", "synthetic"]) == 1


def test_localizer_evaluation_on_the_mapping_walk(tmp_path: Path, frames: Path) -> None:
    from luotsi_world.evaluate import evaluate

    build_map(
        frames,
        tmp_path / "map",
        "synth",
        "Synthetic",
        SyntheticBackend(),
        tmp_path / "work",
        embedder=TinyEmbedder(),
    )
    report = evaluate(tmp_path / "map", tmp_path / "work" / "poses_floor.npz")
    assert report["withContinuity"]["queries"] > 50
    assert report["nearestKeyframeMedianMetres"] < 0.5
    assert set(report["singleFrame"]) == set(report["withContinuity"])
