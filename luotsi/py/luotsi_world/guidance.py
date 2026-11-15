"""From a position on the map to the next thing to say: "turn left, 12 metres to the exit".

The Luotsi server routes on the walk graph. This module turns a route, the wearer's
keyframe and the head heading into one instruction: a card for the display (the `Card` of
the contract), a sentence for speech, and the bearing of the way ahead relative to the
head, which is what the phone's stereo ping needs.

Angles are radians, counter-clockwise from +x on the floor. A positive relative bearing
is to the wearer's left.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal, TypedDict

import numpy as np

from luotsi_world.graph import route
from luotsi_world.heading import wrap
from luotsi_world.levels import Levels

Icon = Literal["arrow_up", "arrow_left", "arrow_right", "turn_around", "check", "reroute"]


class Card(TypedDict):
    heading: str
    icon: Icon
    image: str | None
    meta: str


class Guidance(TypedDict):
    card: Card
    say: str
    arrived: bool
    remainingMetres: float
    relativeBearing: float | None
    """Where to walk, relative to the head: 0 ahead, positive left. None on arrival."""
    route: list[int]
    hazards: list[str]
    floors: int
    onStairs: bool
    """True on a staircase: the instruction is to follow it, and there is no bearing."""


AHEAD = math.radians(25)
BEHIND = math.radians(135)


def along(points: np.ndarray, metres: float) -> np.ndarray:
    """The point `metres` along a polyline of floor points, or its end."""
    for a, b in itertools.pairwise(points):
        step = float(np.linalg.norm(b - a))
        if step >= metres and step > 0:
            return a + (b - a) * (metres / step)
        metres -= step
    return points[-1]


def metres_word(metres: float) -> str:
    return "1 metre" if round(metres) == 1 else f"{max(round(metres), 1)} metres"


def guide(
    venue: Mapping[str, Any],
    keyframe: int,
    heading: float | None,
    goal: int,
    goal_label: str,
    arrive_m: float = 1.5,
    look_ahead_m: float = 2.5,
    warn_m: float = 4.0,
    levels: Levels | None = None,
) -> Guidance | None:
    """The instruction for a wearer at `keyframe` who wants to reach keyframe `goal`.

    `heading` is the head heading on the map; None uses the heading of the keyframe.
    Returns None when the walk graph has no way from here to the goal.
    """
    keyframes: Sequence[Mapping[str, Any]] = venue["keyframes"]
    stairs = {mark["keyframe"] for mark in venue["hazards"] if mark["hazard"] == "stairs"}
    # Stairs are where the map is least sure of itself: flights that look the same land on
    # top of each other. A crossing there would be a hole through the floor, so the route
    # keeps to one recorded walk until the stairs are behind it.
    edges = [
        edge
        for edge in venue["edges"]
        if edge["kind"] != "crossing" or (edge["from"] not in stairs and edge["to"] not in stairs)
    ]
    path = route(edges, len(keyframes), keyframe, goal) or route(
        venue["edges"], len(keyframes), keyframe, goal
    )
    if not path:
        return None
    points = np.array([keyframes[index]["position"][:2] for index in path], dtype=np.float64)
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    remaining = float(steps.sum())
    floors = 0 if levels is None else int(levels.level[goal] - levels.level[keyframe])
    floor_text = (
        f"{abs(floors)} {'floor' if abs(floors) == 1 else 'floors'} {'up' if floors > 0 else 'down'}"
        if floors
        else ""
    )
    floor_meta = f", {floor_text}" if floors else ""
    floor_say = f" {floor_text}." if floors else ""

    if remaining <= arrive_m:
        return {
            "card": {
                "heading": goal_label,
                "icon": "check",
                "image": None,
                "meta": f"You are here{floor_meta}",
            },
            "say": f"You have arrived: {goal_label}.{floor_say}",
            "arrived": True,
            "remainingMetres": round(remaining, 1),
            "relativeBearing": None,
            "route": path,
            "hazards": [],
            "floors": floors,
            "onStairs": False,
        }

    target = along(points, look_ahead_m)
    bearing = math.atan2(target[1] - points[0][1], target[0] - points[0][0])
    facing = keyframes[keyframe]["heading"] if heading is None else heading
    relative = wrap(bearing - facing)

    # Hazards on the next few metres of the route, nearest first, each named once.
    marks = {mark["keyframe"]: mark["hazard"] for mark in venue["hazards"]}
    reach = np.concatenate([[0.0], np.cumsum(steps)])
    hazards = list(
        dict.fromkeys(
            marks[index]
            for index, metres in zip(path, reach, strict=True)
            if metres <= warn_m and index in marks
        )
    )

    icon: Icon
    on_stairs = keyframe in stairs
    if on_stairs:
        # On a staircase there is one way to go, and the turn the map suggests is noise.
        icon, title, spoken = "arrow_up", "Follow the stairs", "Follow the stairs"
    elif abs(relative) <= AHEAD:
        icon, title, spoken = "arrow_up", "Straight ahead", "Straight ahead"
    elif abs(relative) >= BEHIND:
        icon, title, spoken = "turn_around", "Turn around", "Turn around"
    elif relative > 0:
        icon, title, spoken = "arrow_left", "Turn left", "Turn left"
    else:
        icon, title, spoken = "arrow_right", "Turn right", "Turn right"

    distance = f"{metres_word(remaining)} to {goal_label}"
    if on_stairs:
        hazards = [hazard for hazard in hazards if hazard != "stairs"]
    warning = "".join(f" Careful: {hazard} ahead." for hazard in hazards)
    return {
        "card": {"heading": title, "icon": icon, "image": None, "meta": distance + floor_meta},
        "say": f"{spoken}. {distance}.{warning}{floor_say}",
        "arrived": False,
        "remainingMetres": round(remaining, 1),
        "relativeBearing": None if on_stairs else round(relative, 3),
        "route": path,
        "hazards": hazards,
        "floors": floors,
        "onStairs": on_stairs,
    }
