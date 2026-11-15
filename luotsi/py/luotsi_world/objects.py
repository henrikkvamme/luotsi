"""An inventory of the things in the venue, each with a place on the map.

Search answers one question at a time. The inventory is built once: an open-vocabulary
detector looks for a list of ordinary things (chairs, doors, bins, screens) in every
keyframe, each box is lifted into the floor frame through the point cloud, and detections
of the same thing from several keyframes become one object. Then "the nearest chair" or
"how many doors are on this corridor" is a lookup, and the 3D page has things to draw.

`objects.json` in the map directory holds the result. Detection needs the GPU box.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from luotsi_world.keyframes import quaternion_to_rotation
from luotsi_world.mapdir import load_map
from luotsi_world.ply import read_ply
from luotsi_world.semantics import DEFAULT_FOCAL, lift, load_focals, nearest_keyframe

VOCABULARY: tuple[str, ...] = (
    "chair",
    "table",
    "sofa",
    "door",
    "staircase",
    "elevator",
    "trash bin",
    "screen",
    "vending machine",
    "coffee machine",
    "water dispenser",
    "fire extinguisher",
    "exit sign",
    "banner",
    "plant",
    "counter",
    "coat rack",
)

Box = tuple[float, float, float, float]


@dataclass
class Detection:
    label: str
    score: float
    box: Box
    """x0, y0, x1, y1 as fractions of the frame."""


class Detector(Protocol):
    name: str

    def detect(self, image: np.ndarray, labels: Sequence[str]) -> list[Detection]: ...


class OwlDetector:
    """OWLv2 (needs torch and transformers; runs on the GPU box)."""

    def __init__(self, model: str = "google/owlv2-base-patch16-ensemble", threshold: float = 0.25):
        try:
            import torch
            from transformers import Owlv2ForObjectDetection, Owlv2Processor
        except ImportError as error:
            raise RuntimeError(
                "The object inventory needs torch and transformers (chili/setup.sh)."
            ) from error

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.processor = Owlv2Processor.from_pretrained(model)
        self.model = Owlv2ForObjectDetection.from_pretrained(model).to(self.device).eval()
        self.threshold = threshold
        self.name = model

    def detect(self, image: np.ndarray, labels: Sequence[str]) -> list[Detection]:
        torch = self.torch
        height, width = image.shape[:2]
        # OWLv2 pads the frame to a square at the bottom right, and its boxes are in that square.
        side = max(height, width)
        prompts = [f"a photo of a {label}" for label in labels]
        with torch.inference_mode():
            inputs = self.processor(text=[prompts], images=image, return_tensors="pt").to(
                self.device
            )
            outputs = self.model(**inputs)
            result = self.processor.post_process_grounded_object_detection(
                outputs=outputs,
                target_sizes=torch.tensor([[side, side]], device=self.device),
                threshold=self.threshold,
            )[0]
        found: list[Detection] = []
        for box, score, index in zip(
            result["boxes"].tolist(),
            result["scores"].tolist(),
            result["labels"].tolist(),
            strict=True,
        ):
            x0, y0, x1, y1 = box
            found.append(
                Detection(
                    label=labels[int(index)],
                    score=float(score),
                    box=(
                        float(np.clip(x0 / width, 0, 1)),
                        float(np.clip(y0 / height, 0, 1)),
                        float(np.clip(x1 / width, 0, 1)),
                        float(np.clip(y1 / height, 0, 1)),
                    ),
                )
            )
        return found


def merge_objects(
    seen: Sequence[tuple[int, Detection, np.ndarray]], radius_m: float = 0.7
) -> list[dict]:
    """Detections (keyframe, detection, floor position) of one thing become one object.

    Same label and within `radius_m`: the strongest detection starts an object and weaker
    ones near it join. The position is the median of its detections.
    """
    groups: list[list[tuple[int, Detection, np.ndarray]]] = []
    for item in sorted(seen, key=lambda entry: -entry[1].score):
        for group in groups:
            if group[0][1].label != item[1].label:
                continue
            centre = np.median(np.stack([member[2] for member in group]), axis=0)
            if np.linalg.norm(centre - item[2]) < radius_m:
                group.append(item)
                break
        else:
            groups.append([item])
    objects = []
    for group in groups:
        centre = np.median(np.stack([member[2] for member in group]), axis=0)
        objects.append(
            {
                "label": group[0][1].label,
                "position": [round(float(v), 3) for v in centre],
                "score": round(group[0][1].score, 3),
                "seen": len(group),
                "seenFrom": group[0][0],
                "box": [round(v, 3) for v in group[0][1].box],
            }
        )
    return objects


def build_inventory(
    map_dir: Path,
    detector: Detector,
    labels: Sequence[str] = VOCABULARY,
    min_seen: int = 2,
    sure_score: float = 0.4,
) -> list[dict]:
    """Detect, lift and merge over every keyframe; write objects.json and return its objects.

    An object is kept when `min_seen` keyframes saw it, or one saw it with `sure_score`:
    a single weak detection is more often a mistake than a thing.
    """
    venue = load_map(map_dir)
    keyframes = venue["keyframes"]
    positions = np.array([k["position"] for k in keyframes], dtype=np.float64)
    focal = load_focals(map_dir)
    cloud = read_ply(map_dir / venue["cloud"]["file"])[0].astype(np.float64)

    seen: list[tuple[int, Detection, np.ndarray]] = []
    for index, keyframe in enumerate(keyframes):
        if keyframe["image"] is None:
            continue
        image = cv2.imread(str(map_dir / keyframe["image"]), cv2.IMREAD_COLOR)
        if image is None:
            continue
        rotation = quaternion_to_rotation(np.array(keyframe["rotation"]))
        for detection in detector.detect(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), labels):
            where = lift(
                detection.box, positions[index], rotation, focal.get(index, DEFAULT_FOCAL), cloud
            )
            if where is not None:
                seen.append((index, detection, where))

    objects = [
        item
        for item in merge_objects(seen)
        if item["seen"] >= min_seen or item["score"] >= sure_score
    ]
    for number, item in enumerate(objects):
        item["id"] = number
        item["keyframe"] = nearest_keyframe(np.array(item["position"]), positions)
    record = {"version": 1, "mapId": venue["id"], "detector": detector.name, "objects": objects}
    (map_dir / "objects.json").write_text(json.dumps(record, indent=1))
    return objects


def load_objects(map_dir: Path) -> list[dict]:
    path = map_dir / "objects.json"
    return json.loads(path.read_text())["objects"] if path.exists() else []


def nearest_objects(
    objects: Sequence[dict], label: str | None, near: Sequence[float] | None, top: int = 5
) -> list[dict]:
    """Objects whose label contains `label`, nearest to the floor point `near` first."""
    wanted = [
        item for item in objects if label is None or label.lower().rstrip("s") in item["label"]
    ]
    if near is None:
        return sorted(wanted, key=lambda item: -item["score"])[:top]
    origin = np.array(near[:2], dtype=np.float64)
    ranked = sorted(
        wanted, key=lambda item: float(np.linalg.norm(np.array(item["position"][:2]) - origin))
    )
    return [
        {**item, "metres": round(float(np.linalg.norm(np.array(item["position"][:2]) - origin)), 1)}
        for item in ranked[:top]
    ]
