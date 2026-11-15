"""Storeys from the well-populated camera heights of a mapping walk."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Levels:
    heights: list[float]
    level: np.ndarray
    on_stairs: np.ndarray
    names: list[str] = field(default_factory=list)
    texts_by_keyframe: Mapping[int, Sequence[str]] = field(default_factory=dict)

    def name(self, index: int) -> str:
        return self.names[index] if self.names else f"level {index + 1}"


def assign_levels(keyframe_z: Sequence[float] | np.ndarray) -> Levels:
    """Find 0.2 m histogram peaks, suppressing the weaker peaks within 1.2 m.

    Heights are camera heights, not floor elevations. A walk without a populated
    peak falls back to its median height; an empty walk has no levels.
    """
    z = np.asarray(keyframe_z, dtype=np.float64)
    if z.ndim != 1 or not np.all(np.isfinite(z)):
        raise ValueError("Keyframe heights must be a finite one-dimensional array")
    if not len(z):
        return Levels([], np.array([], dtype=int), np.array([], dtype=bool))
    bins = np.floor(z / 0.2).astype(int)
    counts = Counter(int(value) for value in bins)
    threshold = max(4, int(np.ceil(0.06 * len(z))))
    peaks = [
        index
        for index, count in counts.items()
        if count >= threshold and count >= counts[index - 1] and count >= counts[index + 1]
    ]
    heights: list[float] = []
    for index in sorted(peaks, key=lambda index: (-counts[index], index)):
        height = float(np.median(z[bins == index]))
        if all(abs(height - kept) >= 1.2 for kept in heights):
            heights.append(height)
    heights = sorted(heights) or [float(np.median(z))]
    distance = np.abs(z[:, None] - np.array(heights))
    return Levels(heights, np.argmin(distance, axis=1), np.min(distance, axis=1) > 0.45)


def name_levels(levels: Levels, texts_by_keyframe: Mapping[int, Sequence[str]]) -> list[str]:
    """Prefer letter-number storey signs, ignoring labels tied across storeys.

    Count a label once per frame, so repeated OCR in one image is not extra evidence.
    Staircase frames do not vote for the name of a landing.
    """
    counts: list[Counter[str]] = [Counter() for _ in levels.heights]
    for keyframe, texts in texts_by_keyframe.items():
        if levels.on_stairs[keyframe]:
            continue
        labels = {text.strip() for text in texts if re.fullmatch(r"[A-Z]?\d{1,2}", text.strip())}
        counts[int(levels.level[keyframe])].update(labels)
    names: list[str] = []
    for index, votes in enumerate(counts):
        candidates = [
            label
            for label, count in votes.items()
            if all(other[label] != count for j, other in enumerate(counts) if j != index)
        ]
        candidates.sort(key=lambda label: (not label[0].isalpha(), -votes[label], label))
        names.append(candidates[0] if candidates else f"level {index + 1}")
    return names
