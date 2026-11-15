"""How well does the localizer find the wearer? Measured on frames with known positions.

The mapping walk gives a floor position for every frame, and only the keyframes go into
the index. So each frame that is not a keyframe is a query with a known answer: the
localizer should name a keyframe near where that frame was taken.

This is the easy case: same walk, same light, same people in view. A second walk of the
same venue is the honest test, and this module takes one the same way (any frames with
floor poses). Read the numbers as an upper bound until then.

    python -m luotsi_world.evaluate <map-dir> <work-dir>/poses_floor.npz
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from luotsi_world.embed import Embedder, load_index, make_embedder, read_rgb
from luotsi_world.localize import Localizer
from luotsi_world.mapdir import load_map
from luotsi_world.refine import PoseRefiner
from luotsi_world.track import PoseFilter


def evaluate(
    map_dir: Path, poses_file: Path, embedder: Embedder | None = None, every: int = 1
) -> dict:
    """Localize the non-keyframe frames of a walk in order. Distances are floor metres."""
    venue = load_map(map_dir)
    embeddings, name = load_index(map_dir)
    embedder = embedder or make_embedder(name)
    with np.load(poses_file) as saved:
        positions = saved["c2w"][:, :2, 3]
        times = saved["times"]
        paths = [Path(str(path)) for path in saved["paths"]]
    keyframe_xy = np.array([k["position"][:2] for k in venue["keyframes"]])
    keyframe_t = np.array([k["t"] for k in venue["keyframes"]])
    queries = [
        index
        for index in range(0, len(paths), every)
        if np.min(np.abs(keyframe_t - times[index])) > 1e-6
    ]

    def run(prior: bool) -> dict:
        localizer = Localizer(venue, embeddings, embedder)
        errors: list[float] = []
        lost = 0
        for index in queries:
            if not prior:
                localizer.reset()
            fix = localizer.locate(read_rgb(paths[index]), float(times[index]))
            if fix is None:
                lost += 1
                continue
            errors.append(float(np.linalg.norm(keyframe_xy[fix["keyframe"]] - positions[index])))
        found = np.array(errors) if errors else np.array([np.nan])
        return {
            "queries": len(queries),
            "lost": lost,
            "medianMetres": round(float(np.nanmedian(found)), 2),
            "p90Metres": round(float(np.nanpercentile(found, 90)), 2),
            "within1m": round(float(np.mean(found < 1.0)), 3),
            "within2m": round(float(np.mean(found < 2.0)), 3),
        }

    # The best a keyframe answer can do: the distance from each query to its nearest keyframe.
    floor = np.array(
        [np.min(np.linalg.norm(keyframe_xy - positions[index], axis=1)) for index in queries]
    )
    return {
        "map": venue["id"],
        "embedder": name,
        "keyframes": len(keyframe_xy),
        "nearestKeyframeMedianMetres": round(float(np.median(floor)), 2) if len(floor) else None,
        "withContinuity": run(True),
        "singleFrame": run(False),
    }


def evaluate_second_walk(
    map_dir: Path,
    poses_file: Path,
    split_s: float,
    embedder: Embedder | None = None,
    refiner: PoseRefiner | None = None,
) -> dict:
    """A map of two walks reconstructed together, used as map and test.

    Keyframes before `split_s` are the map and frames after it are the queries, so the
    wearer is localized on a walk the index has never seen, with true positions from the
    joint reconstruction. Single-frame retrieval only: this measures the descriptor, with no
    help from continuity. With a `refiner`, each match is also refined to a pose, and the
    position and heading errors of that pose are reported next to the retrieval ones: up to
    three candidate keyframes are tried (`refined`), and the poses go through the same
    filter as live (`tracked`).
    """
    venue = load_map(map_dir)
    embeddings, name = load_index(map_dir)
    embedder = embedder or make_embedder(name)
    with np.load(poses_file) as saved:
        positions = saved["c2w"][:, :2, 3]
        forward = saved["c2w"][:, :2, 2]
        times = saved["times"]
        paths = [Path(str(path)) for path in saved["paths"]]
    keyframes = venue["keyframes"]
    allowed = np.array([k["t"] < split_s for k in keyframes])
    keyframe_xy = np.array([k["position"][:2] for k in keyframes])
    keyframe_heading = np.array([k["heading"] for k in keyframes])
    queries = [index for index in range(len(paths)) if times[index] >= split_s]
    if not allowed.any() or not queries:
        raise ValueError("split_s leaves no map keyframes or no query frames")

    errors: list[float] = []
    turned: list[float] = []
    scores: list[float] = []
    best_possible: list[float] = []
    refined: list[float] = []
    refined_turn: list[float] = []
    rejected = 0
    seconds = 0.0
    tracked: list[float] = []
    supports: list[float] = []
    tracker = PoseFilter()
    for index in queries:
        image = read_rgb(paths[index])
        similarity = embeddings @ embedder.embed([image])[0]
        match = int(np.argmax(np.where(allowed, similarity, -np.inf)))
        errors.append(float(np.linalg.norm(keyframe_xy[match] - positions[index])))
        heading = float(np.arctan2(forward[index, 1], forward[index, 0]))
        delta = keyframe_heading[match] - heading
        turned.append(abs(float(np.degrees(np.arctan2(np.sin(delta), np.cos(delta))))))
        scores.append(float(similarity[match]))
        best_possible.append(
            float(np.min(np.linalg.norm(keyframe_xy[allowed] - positions[index], axis=1)))
        )
        if refiner is not None:
            start = time.perf_counter()
            ranked = np.argsort(-np.where(allowed, similarity, -np.inf))
            tries = [match]
            for other in ranked:
                if len(tries) >= 3:
                    break
                if all(abs(int(other) - chosen) >= 3 for chosen in tries):
                    tries.append(int(other))
            pose = None
            for candidate in tries:
                pose = refiner.refine(venue, map_dir, candidate, image)
                if pose is not None:
                    break
            seconds += time.perf_counter() - start
            steady = tracker.update(
                None if pose is None else pose.position,
                None if pose is None else pose.heading,
                float(times[index]),
            )
            if steady is not None:
                tracked.append(
                    float(np.linalg.norm(np.array(steady.position[:2]) - positions[index]))
                )
            if pose is None:
                rejected += 1
            else:
                refined.append(
                    float(np.linalg.norm(np.array(pose.position[:2]) - positions[index]))
                )
                supports.append(pose.support)
                delta = pose.heading - heading
                refined_turn.append(
                    abs(float(np.degrees(np.arctan2(np.sin(delta), np.cos(delta)))))
                )
    found = np.array(errors)
    report: dict = {}
    if refiner is not None and refined:
        fine = np.array(refined)
        report["refined"] = {
            "rejected": rejected,
            "medianMetres": round(float(np.median(fine)), 2),
            "p90Metres": round(float(np.percentile(fine, 90)), 2),
            "within1m": round(float(np.mean(fine < 1.0)), 3),
            "within2m": round(float(np.mean(fine < 2.0)), 3),
            "medianHeadingErrorDegrees": round(float(np.median(refined_turn)), 0),
            "secondsPerFrame": round(seconds / len(queries), 2),
        }
        backing = np.array(supports)
        report["supportByError"] = {
            "under1m": [
                round(float(v), 2) for v in np.percentile(backing[fine < 1.0], [10, 50, 90])
            ]
            if (fine < 1.0).any()
            else None,
            "over3m": [round(float(v), 2) for v in np.percentile(backing[fine > 3.0], [10, 50, 90])]
            if (fine > 3.0).any()
            else None,
        }
        report["ifSupportAtLeast"] = {
            str(cut): {
                "kept": round(float(np.mean(backing >= cut)), 3),
                "within1m": round(float(np.mean(fine[backing >= cut] < 1.0)), 3),
                "over3m": round(float(np.mean(fine[backing >= cut] > 3.0)), 3),
            }
            for cut in (0.05, 0.1, 0.2, 0.3, 0.4)
            if (backing >= cut).any()
        }
        if tracked:
            steady_errors = np.array(tracked)
            report["tracked"] = {
                "answered": round(len(tracked) / len(queries), 3),
                "medianMetres": round(float(np.median(steady_errors)), 2),
                "p90Metres": round(float(np.percentile(steady_errors, 90)), 2),
                "within1m": round(float(np.mean(steady_errors < 1.0)), 3),
                "within2m": round(float(np.mean(steady_errors < 2.0)), 3),
            }
    return {
        **report,
        "map": venue["id"],
        "embedder": name,
        "mapKeyframes": int(allowed.sum()),
        "queries": len(queries),
        "medianMetres": round(float(np.median(found)), 2),
        "p90Metres": round(float(np.percentile(found, 90)), 2),
        "within1m": round(float(np.mean(found < 1.0)), 3),
        "within2m": round(float(np.mean(found < 2.0)), 3),
        "within4m": round(float(np.mean(found < 4.0)), 3),
        "nearestMapKeyframeMedianMetres": round(float(np.median(best_possible)), 2),
        "medianHeadingDifferenceDegrees": round(float(np.median(turned)), 0),
        "medianSimilarity": round(float(np.median(scores)), 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m luotsi_world.evaluate", description=__doc__)
    parser.add_argument("map_dir", type=Path)
    parser.add_argument("poses", type=Path)
    parser.add_argument("--every", type=int, default=1)
    parser.add_argument(
        "--second-walk-from",
        type=float,
        help="seconds: keyframes before this are the map, frames after it the queries",
    )
    parser.add_argument("--refine", action="store_true", help="also refine each match to a pose")
    args = parser.parse_args(argv)
    if args.second_walk_from is not None:
        report = evaluate_second_walk(
            args.map_dir,
            args.poses,
            args.second_walk_from,
            refiner=PoseRefiner() if args.refine else None,
        )
    else:
        report = evaluate(args.map_dir, args.poses, every=args.every)
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
