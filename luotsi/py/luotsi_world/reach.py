"""The last half metre: where is the thing, relative to the hand or to the middle of the view.

Guidance on the map ends in front of the fridge. From there the wearer needs "left a bit,
down a bit". An open-vocabulary detector finds the thing in the live frame, and the hand
when it is in view, and this module turns the two boxes into a short sentence and a pair
of numbers for a tone or a haptic cue.

Boxes are x0, y0, x1, y1 as fractions of the frame, x from the left and y from the top,
so "down" is a larger y.
"""

from __future__ import annotations

from typing import TypedDict

Box = tuple[float, float, float, float]

NEAR = 0.07
"""Within this fraction of the frame the hand is on the thing, or the thing is centred."""
FAR = 0.22
"""Beyond this the direction is said without "a little"."""


class Reach(TypedDict):
    found: bool
    say: str
    box: list[float] | None
    hand: list[float] | None
    dx: float | None
    """How far right of the hand (or of the middle of the view) the thing is, -1 to 1."""
    dy: float | None
    """How far below it the thing is, -1 to 1."""
    onTarget: bool


def centre(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def words(dx: float, dy: float) -> list[str]:
    """Direction words for an offset, the larger one first."""
    parts: list[tuple[float, str]] = []
    if abs(dx) > NEAR:
        side = "right" if dx > 0 else "left"
        parts.append((abs(dx), side if abs(dx) > FAR else f"a little {side}"))
    if abs(dy) > NEAR:
        way = "down" if dy > 0 else "up"
        parts.append((abs(dy), way if abs(dy) > FAR else f"a little {way}"))
    return [text for _, text in sorted(parts, reverse=True)]


def describe(label: str, target: Box | None, hand: Box | None) -> Reach:
    """What to say for a thing at `target` and a hand at `hand` (None when not in view)."""
    if target is None:
        return {
            "found": False,
            "say": f"I do not see the {label}. Look around slowly.",
            "box": None,
            "hand": None,
            "dx": None,
            "dy": None,
            "onTarget": False,
        }
    tx, ty = centre(target)
    hx, hy = centre(hand) if hand is not None else (0.5, 0.5)
    dx, dy = tx - hx, ty - hy
    where = words(dx, dy)
    on_target = not where
    if hand is not None:
        say = (
            f"Your hand is on the {label}."
            if on_target
            else f"Move your hand {' and '.join(where)}."
        )
    else:
        say = (
            f"The {label} is straight ahead. Reach out."
            if on_target
            else f"The {label} is {' and '.join(where)}."
        )
    return {
        "found": True,
        "say": say,
        "box": [round(v, 3) for v in target],
        "hand": None if hand is None else [round(v, 3) for v in hand],
        "dx": round(dx, 3),
        "dy": round(dy, 3),
        "onTarget": on_target,
    }
