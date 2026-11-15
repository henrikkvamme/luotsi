"""Retrieval localization with metre-based graph continuity and cautious relocalization."""

from collections.abc import Mapping
from typing import Any

import numpy as np

from .embed import Embedder
from .graph import hop_metres
from .types import Fix

THRESHOLDS = {"dinov2": 0.55, "salad": 0.35, "tiny": 0.55}
"""Similarity under which a frame counts as lost. The scale differs per descriptor: on the
corridor, right SALAD matches from another walk had a median similarity of 0.47."""


class Localizer:
    def __init__(
        self,
        map_dict: Mapping[str, Any],
        embeddings: np.ndarray,
        embedder: Embedder,
        threshold: float | None = None,
        window_m: float = 6.0,
        margin: float = 0.04,
        jump_after: int = 3,
    ) -> None:
        self.map = map_dict
        self.embeddings = np.asarray(embeddings, dtype=np.float32)
        if len(self.embeddings) != len(map_dict["keyframes"]) or not len(self.embeddings):
            raise ValueError("Index must have one row per keyframe")
        self.embedder = embedder
        self.threshold = THRESHOLDS.get(embedder.name, 0.55) if threshold is None else threshold
        self.window_m = window_m
        self.margin = margin
        self.jump_after = jump_after
        self.reset()

    def reset(self) -> None:
        """Forget temporal continuity and consecutive lost/outlier counts."""
        self.last: int | None = None
        self.scores: np.ndarray | None = None
        self.lost = 0
        self.outliers = 0

    def locate(self, image_rgb: np.ndarray, t: float) -> Fix | None:
        """Match an RGB frame; return a contract Fix at Unix time t, or None if lost."""
        scores = self.embeddings @ self.embedder.embed([image_rgb])[0]
        scores = np.nan_to_num(scores, nan=-1, posinf=-1, neginf=-1)
        self.scores = scores
        best = int(np.argmax(scores))
        if self.last is not None:
            # All graph edges are traversable; crossings connect revisited walk segments.
            inside = hop_metres(self.map["edges"], len(scores), self.last) <= self.window_m
            local = int(np.argmax(np.where(inside, scores, -np.inf)))
            if (
                not inside[best]
                and scores[best] > scores[local] + self.margin
                and scores[best] >= self.threshold
            ):
                self.outliers += 1
                if self.outliers < self.jump_after:
                    best = local
                else:
                    self.outliers = 0
            else:
                self.outliers = 0
                best = local
        if scores[best] < self.threshold:
            self.lost += 1
            if self.lost >= 5:
                self.reset()
            return None
        self.last = best
        self.lost = 0
        return {
            "mapId": self.map["id"],
            "keyframe": best,
            "similarity": float(np.clip(scores[best], 0, 1)),
            "heading": None,
            "t": float(t),
        }

    def alternates(self, chosen: int, count: int = 2, apart: int = 3) -> list[tuple[int, float]]:
        """Other places the last frame could be: (keyframe, similarity), best first.

        Each is at least `apart` keyframes from `chosen` and from the others, and above the
        lost threshold. A frame that looks like two places gets a second opinion this way:
        the pose refinement can test each against the map.
        """
        if self.scores is None:
            return []
        taken = [chosen]
        found: list[tuple[int, float]] = []
        for index in np.argsort(-self.scores):
            if len(found) >= count or self.scores[index] < self.threshold:
                break
            if all(abs(int(index) - other) >= apart for other in taken):
                taken.append(int(index))
                found.append((int(index), float(self.scores[index])))
        return found

    def accept(self, keyframe: int) -> None:
        """Continue from `keyframe`: the caller confirmed the wearer is there."""
        self.last = keyframe
        self.outliers = 0
