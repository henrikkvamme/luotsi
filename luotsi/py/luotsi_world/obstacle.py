"""Is someone standing in the way?

The route comes from the mapping walk, when the aisle was free. Live, a person can stand
in it. The pose refinement already produces a metric depth map of the live frame, and an
open-vocabulary detector finds people in it, so the distance to each person is a lookup:
the middle of the box, in the depth map. Someone near and in the middle of the view is in
the way of a wearer who is walking where they look.

This is a courtesy, not obstacle avoidance: it sees people the camera sees, in front.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from luotsi_world.objects import Detection


def person_distances(people: Sequence[Detection], depth: np.ndarray) -> list[dict]:
    """Every detected person with a distance: [{metres, x}], x being the box middle, 0 to 1.

    The distance is the median depth of the middle third of the box, where the body is and
    the background is not.
    """
    rows, columns = depth.shape
    found: list[dict] = []
    for person in people:
        x0, y0, x1, y1 = person.box
        third_x, third_y = (x1 - x0) / 3, (y1 - y0) / 3
        top, left = int((y0 + third_y) * rows), int((x0 + third_x) * columns)
        patch = depth[
            top : max(int((y1 - third_y) * rows), top + 1),
            left : max(int((x1 - third_x) * columns), left + 1),
        ]
        valid = patch[np.isfinite(patch) & (patch > 0.05)]
        if len(valid):
            found.append(
                {"metres": round(float(np.median(valid)), 2), "x": round((x0 + x1) / 2, 3)}
            )
    return sorted(found, key=lambda item: item["metres"])


def nearest_person_ahead(
    people: Sequence[Detection],
    depth: np.ndarray,
    within_m: float = 2.5,
    centre: tuple[float, float] = (0.25, 0.75),
    beyond_m: float = 0.8,
) -> float | None:
    """Metres to the nearest detected person who is in the way, or None.

    In the way: the middle of the box lies in the central `centre` band of the frame, and
    the person is nearer than `within_m` and further than `beyond_m`. The near limit is for
    the wearer's own arm: reaching for a door handle or a locker it is in the middle of the
    view at 0.3 to 0.7 m, and the detector calls it a person.
    """
    ahead = [
        item["metres"]
        for item in person_distances(people, depth)
        if centre[0] <= item["x"] <= centre[1] and beyond_m <= item["metres"] <= within_m
    ]
    return min(ahead) if ahead else None
