"""Write a Luotsi map directory: map.json plus geometry.glb, as docs/CONTRACT.md says.

The mapping microservice calls write_map() at the end of a walk. Everything it
takes is in the floor frame: metres, z up, the floor at z = 0.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

CONTRACT_VERSION = 2


@dataclass
class Keyframe:
    position: np.ndarray
    rotation: np.ndarray
    t: float
    image: str | None = None


@dataclass
class Place:
    id: str
    label: str
    keyframe: int
    hazards: list[str] = field(default_factory=list)
    signs: list[str] = field(default_factory=list)


def quaternion(rotation: np.ndarray) -> list[float]:
    m = rotation
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = math.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s]
    return [float(value) for value in q]


def _pad(data: bytes, filler: bytes) -> bytes:
    return data + filler * ((4 - len(data) % 4) % 4)


def write_glb(
    path: Path,
    vertices: np.ndarray,
    faces: np.ndarray,
    colours: np.ndarray | None,
    first_keyframe: np.ndarray | None,
) -> None:
    """GLB with POSITION, COLOR_0 (uchar RGBA), _KEYFRAME (float) and uint32 indices.

    glTF is y up, so the floor frame (x, y, z) is written as (x, z, -y).
    """
    gl = np.stack([vertices[:, 0], vertices[:, 2], -vertices[:, 1]], axis=1).astype("<f4")
    blobs: list[bytes] = []
    views: list[dict] = []
    accessors: list[dict] = []
    attributes: dict[str, int] = {}

    def add(data: np.ndarray, component: int, kind: str, target: int, extra: dict | None = None) -> int:
        offset = sum(len(blob) for blob in blobs)
        raw = _pad(data.tobytes(), b"\x00")
        blobs.append(raw)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": data.nbytes, "target": target})
        accessors.append(
            {"bufferView": len(views) - 1, "componentType": component, "count": int(data.shape[0]), "type": kind}
            | (extra or {})
        )
        return len(accessors) - 1

    attributes["POSITION"] = add(
        gl, 5126, "VEC3", 34962, {"min": gl.min(axis=0).tolist(), "max": gl.max(axis=0).tolist()}
    )
    if colours is not None:
        rgba = np.concatenate([colours.astype(np.uint8), np.full((len(colours), 1), 255, np.uint8)], axis=1)
        attributes["COLOR_0"] = add(rgba, 5121, "VEC4", 34962, {"normalized": True})
    if first_keyframe is not None:
        attributes["_KEYFRAME"] = add(first_keyframe.astype("<f4"), 5126, "SCALAR", 34962)
    indices = add(faces.astype("<u4").reshape(-1), 5125, "SCALAR", 34963)

    binary = b"".join(blobs)
    document = {
        "asset": {"version": "2.0", "generator": "luotsi py/luotsi_map.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": attributes, "indices": indices, "mode": 4}]}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    text = _pad(json.dumps(document, separators=(",", ":")).encode(), b" ")
    total = 12 + 8 + len(text) + 8 + len(binary)
    path.write_bytes(
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(text), 0x4E4F534A)
        + text
        + struct.pack("<II", len(binary), 0x004E4942)
        + binary
    )


def walk_edges(positions: np.ndarray, crossing_metres: float = 0.8, min_gap: int = 10) -> list[dict]:
    floor = positions[:, :2]
    edges = [
        {"from": index, "kind": "walk", "metres": float(np.linalg.norm(floor[index + 1] - floor[index])), "to": index + 1}
        for index in range(len(floor) - 1)
    ]
    for a in range(len(floor)):
        distances = np.linalg.norm(floor[a + min_gap + 1 :] - floor[a], axis=1)
        for offset in np.flatnonzero(distances < crossing_metres):
            b = a + min_gap + 1 + int(offset)
            edges.append({"from": a, "kind": "crossing", "metres": float(distances[offset]), "to": b})
    return edges


def write_map(
    directory: Path,
    *,
    map_id: str,
    name: str,
    vertices: np.ndarray,
    faces: np.ndarray,
    colours: np.ndarray | None,
    first_keyframe: np.ndarray | None,
    keyframes: list[Keyframe],
    places: list[Place],
    source: dict[str, str],
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_glb(directory / "geometry.glb", vertices, faces, colours, first_keyframe)
    positions = np.array([keyframe.position for keyframe in keyframes])
    document = {
        "bounds": {"max": vertices.max(axis=0).tolist(), "min": vertices.min(axis=0).tolist()},
        "createdAt": datetime.now(UTC).isoformat(),
        "edges": walk_edges(positions),
        "geometry": {"file": "geometry.glb"},
        "hazards": [{"hazard": hazard, "keyframe": place.keyframe} for place in places for hazard in place.hazards],
        "id": map_id,
        "keyframes": [
            {
                "heading": float(math.atan2(keyframe.rotation[1, 2], keyframe.rotation[0, 2])),
                "id": index,
                "image": keyframe.image,
                "position": [float(value) for value in keyframe.position],
                "rotation": quaternion(keyframe.rotation),
                "t": float(keyframe.t),
            }
            for index, keyframe in enumerate(keyframes)
        ],
        "name": name,
        "places": [
            {"hazards": place.hazards, "id": place.id, "keyframe": place.keyframe, "label": place.label, "signs": place.signs}
            for place in places
        ],
        "source": source,
        "version": CONTRACT_VERSION,
    }
    (directory / "map.json").write_text(json.dumps(document, indent=1) + "\n")
