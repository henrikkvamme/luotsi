"""Robust world-to-floor alignment. The floor frame is z-up, in metres."""

import math
from dataclasses import dataclass

import numpy as np

from .recon.base import Reconstruction


@dataclass
class FloorFrame:
    """World-to-floor similarity and camera height in metres."""

    transform: np.ndarray
    scale: float
    inlier_ratio: float
    camera_height: float
    plausible: bool


RANSAC_MAX_POINTS = 60_000


def apply(transform: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Apply a world-to-floor similarity to row-vector points."""
    return np.asarray(points) @ transform[:3, :3].T + transform[:3, 3]


def apply_pose(transform: np.ndarray, c2w: np.ndarray) -> np.ndarray:
    """Transform camera-to-world poses; camera-to-floor rotations remain unit scale."""
    scale = np.cbrt(np.linalg.det(transform[:3, :3]))
    if scale <= 0:
        raise ValueError("Expected a positive-scale similarity")
    result = np.array(c2w, dtype=np.float64, copy=True)
    result[..., :3, :3] = (transform[:3, :3] / scale) @ c2w[..., :3, :3]
    result[..., :3, 3] = apply(transform, c2w[..., :3, 3])
    return result


def lowest_level(
    points: np.ndarray,
    centres: np.ndarray,
    normal: np.ndarray,
    anchor: np.ndarray,
    metric: bool,
    rng: np.random.Generator,
) -> tuple[float, float] | None:
    """A lower level that is the real floor, as (level along the normal, slab half-width).

    The largest plane under the cameras is not always the floor: a walk between desks or
    stands sees far more table top than floor (in our office test the floor held 14 % as
    many points as the desks). So the heights of all points along the fitted normal are
    binned and the lowest clear peak wins.

    A metric reconstruction says how high the cameras are, which is the stronger test: the
    peak must put them 0.9 to 2.3 m up (a seated or a standing wearer) and hold 8 % of the
    fullest level. A level further down is a floor below, seen over a railing, or a
    reflection in a glossy floor. Without metric scale the peak must hold 35 %.
    Returns None when the fitted plane already is that level, or nothing qualifies.
    """
    if len(points) > 400_000:
        points = points[rng.choice(len(points), 400_000, replace=False)]
    levels = points @ normal
    plane = float(anchor @ normal)
    camera = float(np.median(centres @ normal))
    height = camera - plane
    if height <= 0:
        return None
    width = max(0.03 * height, 0.04) if metric else 0.03 * height
    edges = np.arange(
        plane - (2.5 if metric else 2.0 * height), camera - 0.3 * height + width, width
    )
    if len(edges) < 4:
        return None
    counts, _ = np.histogram(levels, edges)
    smooth = np.convolve(counts.astype(np.float64), np.ones(3), "same")
    need = (0.08 if metric else 0.35) * float(np.max(smooth))
    for index in range(len(smooth)):
        if smooth[index] < need or smooth[index] < float(
            np.max(smooth[max(0, index - 2) : index + 3])
        ):
            continue
        level = float((edges[index] + edges[index + 1]) / 2)
        if metric and not 0.9 <= camera - level <= 2.3:
            continue
        return None if level >= plane - 1.5 * width else (level, width)
    return None


def level_under_cameras(
    points: np.ndarray, centres: np.ndarray, normal: np.ndarray, metric: bool
) -> float:
    """The floor's level along a known up direction.

    With metric scale each camera votes with the floor right under it: of the points
    within a metre of it on the plan and 0.6 to 2.6 m below it, the fullest height. The
    floor level is the median over the cameras. Looking only under each camera keeps the
    floors of other storeys and of stair flights out of the vote; one histogram over the
    whole cloud put the floor half a metre too high on a walk that included a staircase.
    Without metric scale the fullest height under the cameras as a whole has to do.
    """
    levels = points @ normal
    if metric:
        if len(centres) > 150:
            centres = centres[np.linspace(0, len(centres) - 1, 150).astype(int)]
        flat = points - levels[:, None] * normal
        votes: list[float] = []
        for centre in centres:
            height = float(centre @ normal)
            near = np.linalg.norm(flat - (centre - height * normal), axis=1) < 1.0
            below = height - levels[near]
            below = below[(below > 0.6) & (below < 2.6)]
            if len(below) < 50:
                continue
            counts, edges = np.histogram(below, np.arange(0.6, 2.64, 0.04))
            best = int(np.argmax(np.convolve(counts.astype(np.float64), np.ones(3), "same")))
            votes.append(height - float((edges[best] + edges[best + 1]) / 2))
        if votes:
            return float(np.median(votes))
    camera = float(np.median(centres @ normal))
    spread = max(camera - float(np.percentile(levels, 1)), 1e-6)
    low, high, width = camera - spread, camera - 0.2 * spread, 0.02 * spread
    counts, edges = np.histogram(levels, np.arange(low, high + width, width))
    if not len(counts) or int(np.max(counts)) == 0:
        return float(np.percentile(levels, 5))
    smooth = np.convolve(counts.astype(np.float64), np.ones(3), "same")
    best = int(np.argmax(smooth))
    return float((edges[best] + edges[best + 1]) / 2)


WEAK_FLOOR = 0.10
"""Under this share of plane inliers the fitted plane is not trusted for the up direction: in
a corridor walk with stairs it found 4 % and came out 12 degrees off the gravity direction."""


def fit_floor(
    recon: Reconstruction, camera_height: float = 1.6, up_hint: np.ndarray | None = None
) -> FloorFrame:
    """Fit the floor in backend world coordinates, then align and metrically scale it.

    `up_hint` is the up direction in the backend's world frame when something better than
    the point cloud knows it: gravity from the glasses' accelerometer. Then the floor is the
    plane across that direction at the fullest level under the cameras, and no plane is
    fitted for its tilt. Without a hint a plane is fitted, and when its support is weak the
    mean of the cameras' up axes takes the place of the hint.
    """
    centres = recon.c2w[:, :3, 3]
    up = -recon.c2w[:, :3, 1].mean(axis=0)
    up /= np.linalg.norm(up)
    points = recon.points[np.isfinite(recon.points).all(axis=1)].astype(np.float64)
    heights = centres @ up
    margin = max(float(np.ptp(heights)) * 0.05, 1e-6)
    candidates = points[points @ up < np.percentile(heights, 5) - margin]
    if len(candidates) < 500:
        candidates = points[points @ up < np.median(heights)]
    if len(candidates) < 3:
        raise ValueError("Not enough points below the cameras to fit a floor")
    threshold = max(0.02 * float(np.median(heights) - np.median(candidates @ up)), 1e-7)
    rng = np.random.default_rng(0)
    sample = (
        candidates[rng.choice(len(candidates), RANSAC_MAX_POINTS, replace=False)]
        if len(candidates) > RANSAC_MAX_POINTS
        else candidates
    )
    best_plane: tuple[np.ndarray, float] | None = None
    count = 0
    for _ in range(500):
        a, b, c = sample[rng.choice(len(sample), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        norm = np.linalg.norm(normal)
        if norm < 1e-10:
            continue
        normal /= norm
        if abs(normal @ up) < math.cos(math.radians(35)):
            continue
        offset = float(a @ normal)
        mask = np.abs(sample @ normal - offset) < threshold
        if int(mask.sum()) > count:
            best_plane, count = (normal.copy(), offset), int(mask.sum())
    if best_plane is None or count < 3:
        raise ValueError("No plausible floor plane")
    normal, offset = best_plane
    inliers = candidates[np.abs(candidates @ normal - offset) < threshold]
    anchor = inliers.mean(axis=0)
    # A 3x3 covariance avoids allocating a full tall SVD matrix.
    _, _, vt = np.linalg.svd((inliers - anchor).T @ (inliers - anchor))
    normal = vt[-1]
    if normal @ up < 0:
        normal = -normal
    ratio = count / len(sample)
    known = up_hint if up_hint is not None else (up if ratio < WEAK_FLOOR else None)
    if known is not None:
        normal = np.asarray(known, dtype=np.float64) / np.linalg.norm(known)
        few = (
            points
            if len(points) <= 400_000
            else points[rng.choice(len(points), 400_000, replace=False)]
        )
        level = level_under_cameras(few, centres, normal, recon.metric)
        anchor = centres.mean(axis=0) + (level - float(centres.mean(axis=0) @ normal)) * normal
    lower = (
        None
        if known is not None
        else lowest_level(points, centres, normal, anchor, recon.metric, rng)
    )
    if lower is not None:
        level, width = lower
        slab = points[np.abs(points @ normal - level) < width]
        anchor = slab.mean(axis=0)
        _, _, vt = np.linalg.svd((slab - anchor).T @ (slab - anchor))
        refit = vt[-1] if vt[-1] @ normal > 0 else -vt[-1]
        # A thin slab of a small floor patch can tilt; then keep the direction of the big plane.
        if refit @ normal > math.cos(math.radians(8)):
            normal = refit
    height = float(np.median((centres - anchor) @ normal))
    if height <= 0 or camera_height <= 0:
        raise ValueError("Camera must be above the floor")
    scale = 1.0 if recon.metric else camera_height / height
    projected = centres - ((centres - anchor) @ normal)[:, None] * normal
    _, _, vt = np.linalg.svd(
        (projected - projected.mean(axis=0)).T @ (projected - projected.mean(axis=0))
    )
    x = vt[0] - (vt[0] @ normal) * normal
    if np.linalg.norm(x) < 1e-8:
        basis = np.eye(3)[np.argmin(np.abs(normal))]
        x = basis - (basis @ normal) * normal
    x /= np.linalg.norm(x)
    if (centres[-1] - centres[0]) @ x < 0:
        x = -x
    rotation = np.stack([x, np.cross(normal, x), normal])
    translation = np.array(
        [
            2.0 - np.min(scale * (centres @ rotation[0])),
            2.0 - np.min(scale * (centres @ rotation[1])),
            -scale * (anchor @ normal),
        ]
    )
    transform = np.eye(4)
    transform[:3, :3] = scale * rotation
    transform[:3, 3] = translation
    fitted_height = height * scale
    return FloorFrame(
        transform, scale, count / len(sample), fitted_height, 1.0 <= fitted_height <= 2.2
    )
