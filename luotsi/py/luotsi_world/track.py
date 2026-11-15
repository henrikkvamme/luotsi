"""A steady position from single-frame poses.

Each live frame is localized on its own, so a wrong match shows as a jump and a rejected
frame as a gap. A person walks at most about two metres a second, which is enough to tell
the two apart: a pose that the wearer could have walked to is blended in, a pose that is
too far is held back until several in a row agree with it, and a missing pose keeps the
last position for a few seconds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from luotsi_world.heading import wrap


@dataclass
class Tracked:
    position: list[float]
    heading: float
    held: bool
    """True when this is the last good position, because the current frame gave none."""


@dataclass
class PoseFilter:
    blend: float = 0.6
    """Weight of a new pose against the running one."""
    speed_mps: float = 2.0
    slack_m: float = 1.5
    """A pose further than speed * dt + slack from the running one is a suspected jump."""
    jump_after: int = 3
    """This many suspected jumps in a row, agreeing with each other, are believed."""
    hold_s: float = 3.0
    position: np.ndarray | None = None
    heading: float = 0.0
    t: float = 0.0
    pending: list[np.ndarray] = field(default_factory=list)

    def update(
        self, position: list[float] | None, heading: float | None, t: float
    ) -> Tracked | None:
        """Feed one frame's pose (or None when it had none). Returns the steady pose, or None."""
        if position is None or heading is None:
            if self.position is None or t - self.t > self.hold_s:
                self.position = None
                self.pending = []
                return None
            return Tracked([round(float(v), 3) for v in self.position], self.heading, True)

        new = np.array(position, dtype=np.float64)
        if self.position is None:
            self.position, self.heading, self.t = new, heading, t
            return Tracked(position, heading, False)

        reach = self.speed_mps * max(t - self.t, 0.0) + self.slack_m
        if float(np.linalg.norm(new - self.position)) > reach:
            # Too far to have walked. Believe it only when the next frames say the same.
            if self.pending and float(np.linalg.norm(new - self.pending[-1])) > self.slack_m:
                self.pending = []
            self.pending.append(new)
            if len(self.pending) < self.jump_after:
                if t - self.t > self.hold_s:
                    self.position = None
                    return None
                return Tracked([round(float(v), 3) for v in self.position], self.heading, True)
            self.position, self.heading = new, heading
        else:
            self.position = self.position + self.blend * (new - self.position)
            self.heading = wrap(self.heading + self.blend * wrap(heading - self.heading))
        self.pending = []
        self.t = t
        return Tracked([round(float(v), 3) for v in self.position], round(self.heading, 4), False)


def heading_between(a: float, b: float) -> float:
    """Smallest angle from `a` to `b`, radians."""
    return abs(math.atan2(math.sin(b - a), math.cos(b - a)))
