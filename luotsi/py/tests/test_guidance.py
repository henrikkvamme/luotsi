"""Guidance on an L-shaped walk: 10 m along +x, then 10 m along +y."""

import math

import numpy as np

from luotsi_world.guidance import guide
from luotsi_world.levels import Levels


def l_walk() -> dict:
    positions = [[float(i), 0.0, 1.6] for i in range(11)] + [
        [10.0, float(j), 1.6] for j in range(1, 11)
    ]
    keyframes = [
        {"id": i, "position": p, "heading": 0.0 if i < 10 else math.pi / 2}
        for i, p in enumerate(positions)
    ]
    edges = [{"from": i, "to": i + 1, "kind": "walk", "metres": 1.0} for i in range(20)]
    return {
        "keyframes": keyframes,
        "edges": edges,
        "hazards": [{"hazard": "stairs", "keyframe": 13}],
    }


def test_straight_then_left_then_arrive():
    venue = l_walk()
    start = guide(venue, 0, None, 20, "Exit")
    assert start is not None
    assert start["card"]["icon"] == "arrow_up"
    assert start["card"]["meta"] == "20 metres to Exit"
    assert start["remainingMetres"] == 20.0 and not start["arrived"]
    assert start["floors"] == 0

    corner = guide(venue, 10, 0.0, 20, "Exit")
    assert corner is not None
    assert corner["card"]["icon"] == "arrow_left"
    assert corner["relativeBearing"] is not None and corner["relativeBearing"] > 1.4
    assert corner["hazards"] == ["stairs"] and "stairs ahead" in corner["say"]

    done = guide(venue, 19, None, 20, "Exit")
    assert done is not None and done["arrived"] and done["card"]["icon"] == "check"
    assert done["relativeBearing"] is None


def test_head_heading_changes_the_instruction():
    venue = l_walk()
    looking_back = guide(venue, 3, math.pi, 20, "Exit")
    assert looking_back is not None and looking_back["card"]["icon"] == "turn_around"
    looking_left = guide(venue, 3, math.pi / 2, 20, "Exit")
    assert looking_left is not None and looking_left["card"]["icon"] == "arrow_right"


def test_walking_the_route_backwards_and_no_route():
    venue = l_walk()
    back = guide(venue, 20, None, 0, "Entrance")
    assert back is not None and back["card"]["icon"] == "turn_around"
    venue["edges"] = venue["edges"][:5]
    assert guide(venue, 0, None, 20, "Exit") is None


def test_guidance_across_storeys_adds_floors_without_changing_other_fields():
    venue = l_walk()
    levels = Levels(
        [1.5, 4.0, 6.5], np.array([0] * 7 + [1] * 7 + [2] * 7), np.zeros(21, dtype=bool)
    )
    for start, goal, floors, text in [(0, 20, 2, "2 floors up"), (10, 0, -1, "1 floor down")]:
        baseline = guide(venue, start, None, goal, "Exit")
        result = guide(venue, start, None, goal, "Exit", levels=levels)
        assert baseline is not None and result is not None
        assert result["floors"] == floors
        assert result["say"] == f"{baseline['say']} {text}."
        assert result["card"]["meta"] == f"{baseline['card']['meta']}, {text}"
        for field in ("arrived", "remainingMetres", "relativeBearing", "route", "hazards"):
            assert result[field] == baseline[field]
    same = guide(venue, 0, None, 5, "Exit", levels=levels)
    assert same == guide(venue, 0, None, 5, "Exit")
    arrived = guide(venue, 19, None, 20, "Exit", levels=levels)
    assert arrived is not None and arrived["floors"] == 0


def test_floors_are_reported_even_when_existing_arrival_distance_is_met():
    venue = l_walk()
    levels = Levels([1.5, 4.0], np.array([0] * 20 + [1]), np.zeros(21, dtype=bool))
    result = guide(venue, 19, None, 20, "Exit", levels=levels)
    assert result is not None and result["arrived"]
    assert result["floors"] == 1
    assert result["say"].endswith("1 floor up.")
    assert result["card"]["meta"].endswith("1 floor up")


def test_on_stairs_the_instruction_is_to_follow_them_and_crossings_are_not_taken():
    venue = l_walk()
    venue["hazards"] = [{"hazard": "stairs", "keyframe": k} for k in range(8, 13)]
    # A crossing out of the staircase that would cut the corner.
    venue["edges"].append({"from": 9, "to": 16, "kind": "crossing", "metres": 0.4})
    on = guide(venue, 9, math.pi, 20, "Exit")
    assert on is not None and on["onStairs"]
    assert on["card"]["heading"] == "Follow the stairs" and on["relativeBearing"] is None
    assert on["say"].startswith("Follow the stairs. ") and "Careful" not in on["say"]
    assert on["route"][:3] == [9, 10, 11]
    before = guide(venue, 5, None, 20, "Exit")
    assert before is not None and not before["onStairs"] and "stairs ahead" in before["say"]
