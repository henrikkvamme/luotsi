"""Landmark logic without a model: lifting boxes through the cloud, merging, places."""

from typing import Literal

import numpy as np

from luotsi_world.semantics import (
    HazardName,
    Kind,
    Observation,
    Sighting,
    lift,
    merge,
    to_places,
)


def sighting(
    kind: Kind,
    label: str,
    box: tuple[float, float, float, float] = (0.4, 0.4, 0.6, 0.6),
    confidence: Literal["sure", "unsure"] = "sure",
    hazard: HazardName = "none",
    text: str = "",
) -> Sighting:
    x0, y0, x1, y1 = box
    return Sighting(
        kind=kind,
        label=label,
        text=text,
        x0=x0,
        y0=y0,
        x1=x1,
        y1=y1,
        confidence=confidence,
        hazard=hazard,
    )


def looking_along_x() -> np.ndarray:
    """Camera-to-floor rotation of a level camera that looks along +x (OpenCV camera axes)."""
    return np.array([[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])


def wall(x: float, rng: np.random.Generator, n: int = 4000) -> np.ndarray:
    return np.column_stack([np.full(n, x), rng.uniform(-3, 3, n), rng.uniform(0, 3, n)])


def test_lift_picks_the_near_surface_in_the_box():
    rng = np.random.default_rng(0)
    # A door-sized panel 4 m ahead, and a wall 9 m ahead that the box also covers.
    panel = wall(4.0, rng)
    panel = panel[(np.abs(panel[:, 1]) < 0.5) & (panel[:, 2] > 1.0) & (panel[:, 2] < 2.2)]
    cloud = np.concatenate([panel, wall(9.0, rng)])
    position = np.array([0.0, 0.0, 1.6])
    where = lift((0.4, 0.4, 0.6, 0.6), position, looking_along_x(), (0.8, 1.0), cloud)
    assert where is not None
    assert abs(where[0] - 4.0) < 0.05
    assert abs(where[1]) < 0.4


def test_lift_returns_none_for_an_empty_box():
    cloud = wall(4.0, np.random.default_rng(0))
    behind = lift(
        (0.4, 0.4, 0.6, 0.6), np.array([6.0, 0.0, 1.6]), looking_along_x(), (0.8, 1.0), cloud
    )
    assert behind is None


def test_merge_groups_by_kind_and_distance_and_drops_single_guesses():
    exit_a = np.array([10.0, 2.0, 1.0])
    observations = [
        Observation(3, sighting("exit", "Exit"), exit_a),
        Observation(4, sighting("exit", "EXIT", text="EXIT"), exit_a + np.array([0.4, -0.3, 0.1])),
        Observation(
            5, sighting("exit", "Exit", confidence="unsure"), exit_a + np.array([0.2, 0.5, 0.0])
        ),
        Observation(20, sighting("exit", "Exit"), np.array([2.0, 14.0, 1.0])),
        Observation(
            9, sighting("toilet", "Toilets", text="WC"), exit_a + np.array([0.5, 0.0, 0.0])
        ),
        Observation(12, sighting("stage", "Stage", confidence="unsure"), np.array([5.0, 5.0, 1.0])),
    ]
    landmarks = merge(observations)
    kinds = sorted((landmark.kind, len(landmark.observations)) for landmark in landmarks)
    assert kinds == [("exit", 1), ("exit", 3), ("toilet", 1)]
    near = next(landmark for landmark in landmarks if len(landmark.observations) == 3)
    assert near.signs == ["EXIT"]
    assert near.position is not None and np.linalg.norm(near.position[:2] - exit_a[:2]) < 0.6


def test_merge_joins_unplaced_sightings_seen_close_in_time():
    observations = [
        Observation(7, sighting("info", "Info desk"), None),
        Observation(9, sighting("info", "info desk"), None),
        Observation(40, sighting("info", "Info desk"), None),
    ]
    assert sorted(len(landmark.observations) for landmark in merge(observations)) == [1, 2]


def test_to_places_names_ids_and_hazards():
    keyframes = np.array([[float(i), 0.0, 1.6] for i in range(30)])
    observations = [
        Observation(2, sighting("exit", "Exit"), np.array([5.2, 1.0, 1.0])),
        Observation(25, sighting("exit", "Exit"), np.array([27.1, -1.0, 1.0])),
        Observation(10, sighting("stairs", "Stairs", hazard="stairs"), np.array([12.0, 2.0, 0.5])),
        Observation(15, sighting("door", "Door", hazard="door"), np.array([15.9, 1.0, 1.0])),
        Observation(18, sighting("sign", "Toilets", text="WC ->"), np.array([18.0, 1.0, 2.0])),
    ]
    places, hazards = to_places(merge(observations), keyframes)
    assert sorted((place["id"], place["label"], place["keyframe"]) for place in places) == [
        ("exit", "Exit", 2),
        ("exit-2", "Exit 2", 25),
        ("stairs", "Stairs", 10),
    ]
    assert next(place for place in places if place["id"] == "stairs")["hazards"] == ["stairs"]
    assert sorted((mark["hazard"], mark["keyframe"]) for mark in hazards) == [
        ("door", 15),
        ("stairs", 10),
    ]


def test_a_place_is_where_the_thing_was_seen_largest():
    keyframes = np.array([[float(i), 0.0, 1.6] for i in range(30)])
    here = np.array([8.0, 1.0, 1.0])
    observations = [
        Observation(4, sighting("cloakroom", "Lockers", box=(0.45, 0.45, 0.55, 0.55)), here),
        Observation(6, sighting("cloakroom", "Lockers", box=(0.1, 0.1, 0.9, 0.9)), here),
        Observation(
            9, sighting("cloakroom", "Lockers", box=(0.0, 0.0, 1.0, 1.0), confidence="unsure"), here
        ),
    ]
    places, _ = to_places(merge(observations), keyframes)
    assert [(place["id"], place["keyframe"]) for place in places] == [("lockers", 6)]


def test_stairs_zone_spreads_around_each_yes_and_closes_small_gaps():
    from luotsi_world.semantics import stairs_zone

    assert stairs_zone([0, 3, 6], [], 40) == []
    assert stairs_zone([], [10], 40) == [8, 9, 10, 11, 12]
    # 10 and 16 leave a gap of one keyframe (13) between their stretches: closed.
    assert stairs_zone([], [10, 16], 40) == list(range(8, 19))
    # Far apart: two zones. And the ends of the walk clip.
    assert stairs_zone([], [1, 30], 32) == [0, 1, 2, 3, 28, 29, 30, 31]
