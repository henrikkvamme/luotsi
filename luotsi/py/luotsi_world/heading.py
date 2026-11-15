"""Head heading on the map from the glasses' IMU, kept honest by camera fixes.

The glasses report a fused orientation (Meta's DAT `MWDATMotion`). Its yaw is smooth and
fast but floats: it has an unknown zero against the map, and it drifts when the
magnetometer is missing. A camera fix is the opposite: it is tied to the map, but it comes
once a second and its heading is only that of the mapping walk at the matched keyframe.

So each camera fix votes on the offset between IMU yaw and map heading, the votes are
averaged on the circle, and the heading sent to the server is IMU yaw plus that offset.
Between fixes, and when the camera is lost, the heading still follows the head.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def wrap(angle: float) -> float:
    """Any angle to the range -pi..pi."""
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass
class HeadingTracker:
    """Map heading = `sign` * IMU yaw + offset. Angles in radians, counter-clockwise from +x.

    `sign` is -1 when the IMU's yaw grows clockwise seen from above. `gain` is the weight
    of one new fix; `outlier` is how far a vote may be from the current offset before it
    counts as a wrong match (it still pulls, at a tenth of the weight, so a real change such
    as a relocalization wins after a few fixes).
    """

    sign: float = 1.0
    gain: float = 0.2
    outlier: float = math.radians(60)
    offset: float | None = None
    votes: int = 0

    def observe(self, imu_yaw: float, map_heading: float) -> None:
        """A camera fix: the map heading of the matched keyframe, taken at this IMU yaw."""
        vote = wrap(map_heading - self.sign * imu_yaw)
        if self.offset is None:
            self.offset = vote
            self.votes = 1
            return
        error = wrap(vote - self.offset)
        weight = self.gain if abs(error) < self.outlier else self.gain / 10
        # The first fixes count fully, so the estimate settles in a few frames.
        weight = max(weight, 1.0 / (self.votes + 1)) if abs(error) < self.outlier else weight
        self.offset = wrap(self.offset + weight * error)
        self.votes += 1

    def heading(self, imu_yaw: float) -> float | None:
        """The head heading on the map for this IMU yaw, or None before the first fix."""
        if self.offset is None:
            return None
        return wrap(self.sign * imu_yaw + self.offset)

    def reset(self) -> None:
        self.offset = None
        self.votes = 0
