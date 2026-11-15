"""Contract-validated map directories; positions are floor-frame metres."""

import json
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from jsonschema import Draft202012Validator

from .floor import FloorFrame
from .frames import resize
from .graph import hop_metres
from .keyframes import Keyframes
from .ply import write_ply
from .recon.base import Reconstruction
from .types import Edge, VenueMap


def load_map(map_dir: Path) -> VenueMap:
    """Read map.json without modifying it."""
    return json.loads((map_dir / "map.json").read_text())


def validate_map(map_dict: Mapping[str, Any]) -> list[str]:
    """Validate the exported draft-2020-12 contract, references, ids and reachability."""
    contract_dir = Path(
        os.environ.get("LUOTSI_CONTRACT_DIR", Path(__file__).resolve().parents[2] / "contract")
    )
    schema = json.loads((contract_dir / "venue-map.schema.json").read_text())["schema"]
    problems = [
        f"{'.'.join(map(str, error.absolute_path)) or 'map'}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(map_dict)
    ]
    # Schema errors can leave fields absent or of the wrong type.
    if problems:
        return problems
    keyframes = map_dict["keyframes"]
    n = len(keyframes)
    for i, keyframe in enumerate(keyframes):
        if keyframe["id"] != i:
            problems.append(f"keyframes[{i}] has id {keyframe['id']}, expected {i}")
    for i, edge in enumerate(map_dict["edges"]):
        if not (0 <= edge["from"] < n and 0 <= edge["to"] < n):
            problems.append(f"edges[{i}] joins missing keyframes")
    ids: set[str] = set()
    for place in map_dict["places"]:
        if not 0 <= place["keyframe"] < n:
            problems.append(f"place {place['id']} points at missing keyframe {place['keyframe']}")
        if place["id"] in ids:
            problems.append(f"place id {place['id']} is used twice")
        ids.add(place["id"])
    for i, mark in enumerate(map_dict["hazards"]):
        if not 0 <= mark["keyframe"] < n:
            problems.append(f"hazards[{i}] points at missing keyframe {mark['keyframe']}")
    # JSON Schema numbers include Python NaN/inf, although JSON does not.
    try:
        json.dumps(map_dict, allow_nan=False)
    except ValueError:
        problems.append("Map contains non-finite numbers")
    if not problems:
        distance = hop_metres(map_dict["edges"], n, 0)
        problems.extend(
            f"place {place['id']} is unreachable from keyframe 0"
            for place in map_dict["places"]
            if not np.isfinite(distance[place["keyframe"]])
        )
    return problems


def _save(map_dir: Path, data: Mapping[str, Any]) -> None:
    temporary = map_dir / "map.json.tmp"
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temporary.replace(map_dir / "map.json")


def set_places(map_dir: Path, places: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Replace untrusted destinations only after validating the complete map."""
    data = {**load_map(map_dir), "places": list(places)}
    problems = validate_map(data)
    if problems:
        raise ValueError("\n".join(problems))
    _save(map_dir, data)
    return data


def set_hazards(map_dir: Path, hazards: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Replace the hazard marks only after validating the complete map."""
    data = {**load_map(map_dir), "hazards": list(hazards)}
    problems = validate_map(data)
    if problems:
        raise ValueError("\n".join(problems))
    _save(map_dir, data)
    return data


def write_map(
    out_dir: Path,
    map_id: str,
    name: str,
    recon: Reconstruction,
    floor: FloorFrame,
    keyframes: Keyframes,
    edges: list[Edge],
    cloud: tuple[np.ndarray, np.ndarray, np.ndarray],
    device: str,
    walk: str,
    keyframe_images: bool = True,
) -> VenueMap:
    """Write a floor-aligned cloud and VenueMap, preserving valid reviewed annotations."""
    points, colors, seen = cloud
    n = len(keyframes.frame_index)
    old = load_map(out_dir) if (out_dir / "map.json").exists() else None
    positions = np.round(keyframes.position, 3)
    bounds_points = np.concatenate([points, positions])
    if not len(bounds_points):
        raise ValueError("Empty map")
    minimum = (
        np.minimum(points.min(axis=0) - 0.05, positions.min(axis=0))
        if len(points)
        else positions.min(axis=0) - 0.05
    )
    maximum = (
        np.maximum(points.max(axis=0) + 0.05, positions.max(axis=0))
        if len(points)
        else positions.max(axis=0) + 0.05
    )
    data: VenueMap = {
        "version": 1,
        "id": map_id,
        "name": name,
        "createdAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "source": {"device": device, "reconstruction": recon.name, "walk": walk},
        "bounds": {"min": minimum.tolist(), "max": maximum.tolist()},
        "cloud": {"file": "cloud.ply", "points": len(points)},
        "keyframes": [
            {
                "id": i,
                "position": positions[i].tolist(),
                "rotation": np.round(keyframes.rotation_xyzw[i], 5).tolist(),
                "heading": round(float(keyframes.heading[i]), 5),
                "t": float(keyframes.t[i]),
                "image": f"keyframes/{i:04d}.jpg" if keyframe_images else None,
            }
            for i in range(n)
        ],
        "edges": edges,
        "places": [p for p in old["places"] if 0 <= p["keyframe"] < n] if old else [],
        "hazards": [h for h in old["hazards"] if 0 <= h["keyframe"] < n] if old else [],
    }
    problems = validate_map(data)
    if problems:
        raise ValueError("\n".join(problems))
    out_dir.mkdir(parents=True, exist_ok=True)
    if keyframe_images:
        (out_dir / "keyframes").mkdir(exist_ok=True)
        for i, frame in enumerate(keyframes.frame_index):
            image = cv2.imread(str(recon.frame_paths[frame]))
            if image is None:
                raise ValueError(f"Cannot read frame {recon.frame_paths[frame]}")
            if not cv2.imwrite(
                str(out_dir / f"keyframes/{i:04d}.jpg"),
                resize(image, 640),
                [cv2.IMWRITE_JPEG_QUALITY, 85],
            ):
                raise ValueError("Cannot write keyframe image")
    write_ply(out_dir / "cloud.ply", points, colors, seen)
    _save(out_dir, data)
    return data
