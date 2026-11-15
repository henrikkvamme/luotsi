"""Storey detection, names and destinations without a model or a network."""

import json
from pathlib import Path

import numpy as np
import pytest

from luotsi_world.levels import Levels, assign_levels, name_levels
from luotsi_world.semantics import (
    FrameReading,
    Kind,
    Landmark,
    Observation,
    Sighting,
    annotate,
    fuse_landmarks,
    merge,
    to_places,
)


def two_storeys() -> Levels:
    return assign_levels([1.5] * 20 + [2.1, 2.5, 2.9, 3.3] + [4.0] * 20)


def named_storeys() -> Levels:
    levels = two_storeys()
    levels.texts_by_keyframe = {0: ["E3"], 2: [" E3 "], 4: ["E3"], 25: ["E5"], 27: ["E5"]}
    levels.names = name_levels(levels, levels.texts_by_keyframe)
    return levels


def observation(keyframe: int, kind: Kind = "exit", text: str = "") -> Observation:
    return Observation(
        keyframe,
        Sighting(
            kind=kind,
            label="Stairs" if kind == "stairs" else "Emergency exit",
            text=text,
            x0=0.2,
            y0=0.2,
            x1=0.8,
            y1=0.8,
            confidence="sure",
            hazard="stairs" if kind == "stairs" else "none",
        ),
        None,
    )


def landmark(keyframe: int, xy: float | None, seen: int = 1, kind: Kind = "exit") -> Landmark:
    obs = observation(keyframe, kind, str(keyframe))
    return Landmark(
        kind,
        obs.sighting.label,
        None if xy is None else np.array([xy, 0.0, 1.0]),
        keyframe,
        [str(keyframe)],
        True,
        [obs] * seen,
    )


def test_two_storeys_with_staircase():
    levels = two_storeys()
    assert levels.heights == [1.5, 4.0]
    assert levels.level[:20].tolist() == [0] * 20
    assert levels.level[24:].tolist() == [1] * 20
    assert levels.on_stairs.tolist() == [False] * 20 + [True] * 4 + [False] * 20
    assert levels.level[20:24].tolist() == [0, 0, 1, 1]


def test_single_storey_and_short_walk():
    z = [1.49, 1.51, 1.52, 1.48] * 10
    levels = assign_levels(z)
    assert len(levels.heights) == 1
    assert not levels.on_stairs.any()
    assert not levels.level.any()
    assert assign_levels([1.5, 1.6]).heights == [1.55]
    assert assign_levels([]).heights == []
    with pytest.raises(ValueError, match="finite"):
        assign_levels([float("nan")])


def test_peaks_need_population_and_nearby_peaks_keep_the_fuller():
    levels = assign_levels([1.5] * 40 + [2.3] * 10 + [4.0] * 30 + [7.0] * 3)
    assert levels.heights == [1.5, 4.0]
    # Four samples are still too few when they are less than six percent.
    assert assign_levels([1.5] * 100 + [4.0] * 4).heights == [1.5]


def test_level_names_prefer_letters_ignore_ties_and_stair_frames():
    levels = named_storeys()
    assert levels.names == ["E3", "E5"]
    texts = {i: ["03", "cafe", "E123", "e3", "E3"] for i in range(10)}
    texts.update({24: ["E3", "E5"], 25: ["E5"], 20: ["E9"]})
    assert name_levels(levels, texts) == ["E3", "E5"]
    assert name_levels(levels, {0: ["E3", "E3"], 24: ["E3"]}) == ["level 1", "level 2"]
    assert name_levels(levels, {0: ["03"], 24: ["3"]}) == ["03", "3"]
    assert name_levels(levels, {}) == ["level 1", "level 2"]


def test_fusion_keeps_winner_and_evidence_without_mutating_inputs():
    levels = two_storeys()
    items = [landmark(0, 0.0), landmark(10, 3.5, 3), landmark(25, 3.5), landmark(15, 9.0)]
    fused = fuse_landmarks(items, levels)
    assert len(fused) == 3
    assert fused[0].keyframe == 10
    assert len(fused[0].observations) == 4
    assert fused[0].signs == ["10", "0"]
    assert len(items[1].observations) == 3
    assert items[1].signs == ["10"]
    assert [item.keyframe for item in fused] == [10, 25, 15]


def test_fusion_missing_positions_stair_exclusion_and_destination_kinds():
    levels = two_storeys()
    assert len(fuse_landmarks([landmark(1, None), landmark(7, 8.0)], levels)) == 1
    assert len(fuse_landmarks([landmark(0, None), landmark(7, None)], levels)) == 2
    assert len(fuse_landmarks([landmark(19, 0.0), landmark(20, 0.0)], levels)) == 2
    assert len(fuse_landmarks([landmark(20, 0.0), landmark(21, 0.0)], levels)) == 2
    assert (
        len(fuse_landmarks([landmark(0, 0.0, kind="sign"), landmark(1, 0.0, kind="sign")], levels))
        == 2
    )
    assert len(fuse_landmarks([landmark(0, 0.0), landmark(1, 0.0, kind="lift")], levels)) == 2


def test_one_stairs_destination_per_nearest_level():
    levels = named_storeys()
    items = [
        landmark(0, None, 2, "stairs"),
        landmark(18, None, 3, "stairs"),
        landmark(20, None, 1, "stairs"),
        landmark(22, None, 1, "stairs"),
        landmark(30, None, 4, "stairs"),
    ]
    fused = fuse_landmarks(items, levels)
    assert len(fused) == 2
    assert {item.keyframe for item in fused} == {18, 30}
    assert sorted(len(item.observations) for item in fused) == [5, 6]
    positions = np.column_stack([np.arange(44), np.zeros(44), [1.5] * 24 + [4.0] * 20])
    places, _ = to_places(fused, positions, levels)
    assert sorted(place["label"] for place in places if place["hazards"]) == [
        "Stairs, E3",
        "Stairs, E5",
    ]


def test_initial_merge_does_not_erase_identical_xy_on_different_storeys():
    levels = two_storeys()
    observations = [observation(0), observation(25)]
    for obs in observations:
        obs.position = np.array([0.0, 0.0, 1.0])
    assert len(merge(observations, levels=levels)) == 2


def test_places_carry_names_and_named_level_uses_its_sign_frames():
    levels = named_storeys()
    positions = np.column_stack([np.arange(44), np.zeros(44), [1.5] * 24 + [4.0] * 20])
    places, _ = to_places([landmark(0, None), landmark(25, None)], positions, levels)
    assert [(p["id"], p["label"], p["keyframe"]) for p in places] == [
        ("emergency-exit-e3", "Emergency exit, E3", 0),
        ("emergency-exit-e5", "Emergency exit, E5", 25),
        ("level-e3", "Level E3", 2),
        ("level-e5", "Level E5", 27),
    ]
    levels.names = []
    levels.texts_by_keyframe = {}
    long = landmark(0, None)
    long.label = "A" * 40
    places, _ = to_places([long, landmark(25, None)], positions, levels)
    assert places[0]["label"].endswith(", level 1")
    assert len(places[0]["label"]) == 40
    assert places[1]["label"] == "Emergency exit, level 2"


def test_places_anchor_stays_on_its_storey_and_ids_are_unique():
    levels = named_storeys()
    positions = np.array([[0.0, 0.0, 1.5]] * 24 + [[1.0, 0.0, 4.0]] * 20)
    items = [landmark(25, 0.0), landmark(25, None)]
    for item in items:
        item.label = "A" * 40
    collision = landmark(25, None)
    collision.label = "Level"
    collision.signs = ["E5"]
    places, _ = to_places([*items, collision], positions, levels)
    assert {"level-e5", "level-e5-2"} <= {p["id"] for p in places}
    assert all(p["keyframe"] >= 24 for p in places if p["label"].startswith("A"))
    assert all(p["label"].endswith(", E5") for p in places if p["label"].startswith("A"))
    assert len({p["id"] for p in places}) == len(places)
    assert all(len(p["label"]) <= 40 for p in places)


def test_annotate_records_levels_and_replaces_old_named_level_places(tmp_path: Path, monkeypatch):
    from luotsi_world import semantics

    venue = {
        "id": "building",
        "keyframes": [
            {
                "position": [float(i), 0.0, z],
                "heading": 0.0,
                "rotation": [0, 0, 0, 1],
                "image": f"{i}.jpg",
            }
            for i, z in enumerate([1.5] * 10 + [2.1, 2.8, 3.3] + [4.0] * 10)
        ],
        "cloud": {"file": "cloud.ply"},
        "places": [
            {"id": "hand-added", "label": "Desk", "keyframe": 0, "signs": [], "hazards": []},
            {
                "id": "level-e3",
                "label": "Hand-named level",
                "keyframe": 0,
                "signs": [],
                "hazards": [],
            },
        ],
    }
    for i in range(23):
        (tmp_path / f"{i}.jpg").write_bytes(str(i).encode())
    monkeypatch.setattr(semantics, "load_map", lambda _: venue)
    monkeypatch.setattr(semantics, "read_ply", lambda _: (np.empty((0, 3)), None))
    monkeypatch.setattr(semantics, "lift", lambda *args: None)
    monkeypatch.setattr(semantics, "validate_map", lambda _: [])

    class Reader:
        name = "fake"
        upper = "E5"

        def spot(self, jpeg: bytes) -> FrameReading:
            index = int(jpeg)
            return FrameReading(
                texts=["E3" if index < 10 else self.upper] if index < 10 or index >= 13 else [],
                sightings=[observation(index).sighting] if index in (0, 13) else [],
            )

    reader = Reader()
    record = annotate(tmp_path, reader, stride_m=0)
    assert [level["name"] for level in record["levels"]] == ["E3", "E5"]
    assert [level["height"] for level in record["levels"]] == [1.5, 4.0]
    assert record["frames"][13]["level"] == 1
    assert [item["level"] for item in record["landmarks"]] == [0, 1]
    assert json.loads((tmp_path / "landmarks.json").read_text()) == record
    reader.upper = "E6"
    annotate(tmp_path, reader, stride_m=0)
    ids = {place["id"] for place in venue["places"]}
    assert "hand-added" in ids and "level-e6" in ids
    assert "level-e5" not in ids and "emergency-exit-e5" not in ids
    assert next(p for p in venue["places"] if p["id"] == "level-e3")["label"] == "Hand-named level"
