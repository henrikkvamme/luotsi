"""What is where in the venue: exits, toilets, stairs, stages and signs, found in the walk.

The reconstruction says where the wearer can walk. This pass says what is there. A vision
model reads the keyframes and reports each thing a visitor might ask for, with a box. The
box is lifted into the floor frame through the point cloud, sightings of the same thing
from several keyframes are merged into one landmark, and each landmark becomes a
destination (`places` in map.json) at the keyframe that stands closest to it. A person
reviews the result: these are proposals, and `landmarks.json` keeps the evidence.

    python -m luotsi_world.semantics <map-dir>        # needs Anthropic credentials
"""

from __future__ import annotations

import argparse
import base64
import itertools
import json
import logging
import os
import re
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol, TypeVar

import numpy as np
from pydantic import BaseModel, Field

from luotsi_world.keyframes import quaternion_to_rotation
from luotsi_world.levels import Levels, assign_levels, name_levels
from luotsi_world.mapdir import load_map, validate_map
from luotsi_world.ply import read_ply
from luotsi_world.types import HazardMark, Place

log = logging.getLogger("luotsi_world.semantics")

Kind = Literal[
    "exit",
    "entrance",
    "toilet",
    "stairs",
    "lift",
    "escalator",
    "info",
    "stage",
    "food",
    "cloakroom",
    "seating",
    "room",
    "booth",
    "door",
    "sign",
    "other",
]

HazardName = Literal["none", "stairs", "door", "step", "narrow passage"]

DESTINATION_KINDS: frozenset[str] = frozenset(
    {
        "exit",
        "entrance",
        "toilet",
        "stairs",
        "lift",
        "escalator",
        "info",
        "stage",
        "food",
        "cloakroom",
        "seating",
        "room",
        "booth",
    }
)

DEFAULT_LABEL: dict[str, str] = {
    "exit": "Exit",
    "entrance": "Entrance",
    "toilet": "Toilets",
    "stairs": "Stairs",
    "lift": "Lift",
    "escalator": "Escalator",
    "info": "Info desk",
    "stage": "Stage",
    "food": "Food",
    "cloakroom": "Cloakroom",
    "seating": "Seating",
    "room": "Room",
    "booth": "Booth",
}

DEFAULT_FOCAL = (0.8, 1.0)
"""fx / width and fy / height to assume for a map that has no cameras.json."""

SYSTEM = """\
You read single frames from a walk through an indoor venue, recorded by camera glasses. \
The frames become a map that guides visitors, many of them blind or with low vision, to \
places they ask for by voice: "the exit", "the toilets", "stage two", "the info desk".

For the frame you are given, list each thing a visitor could ask to be guided to, and each \
thing a walking person must be warned about.

- kind: the closest category. "exit" is a way out of the building or an emergency exit, \
"entrance" is the main way in, "room" is a named or numbered room, "booth" is a named stand \
or company table, "door" is a door with no name, "sign" is a sign that only points \
somewhere else (an arrow to the toilets is a "sign", the toilet door is a "toilet").
- label: the short name a visitor would say, at most 40 characters, in the language of the \
sign when there is one. Use the printed name when it has one ("Stage B", "Room 204", \
"Valio"). Otherwise a plain name ("Exit", "Toilets", "Stairs"). Name the place and not \
its sign: "Emergency exit", never "Emergency exit sign".
- text: the text printed on or next to it, exactly as written, or an empty string.
- x0, y0, x1, y1: a tight box around the thing itself (the doorway, the staircase, the \
desk), as fractions of the frame, with x from the left edge and y from the top edge. Box \
the doorway and not the small sign above it, since the wearer walks to the doorway.
- confidence: "sure" only when you can see what it is. A guess from a blurred or distant \
shape is "unsure".
- hazard: "stairs", "door", "step" or "narrow passage" when a person walking there needs \
the warning, else "none".

Also give:
- caption: one plain sentence that says where this is and what stands out, as you would \
tell a person who cannot see it ("A corridor with a red sofa on the left and glass doors \
at the end"). No guesses about what is out of view.
- texts: every piece of printed text you can read in the frame, each exactly as written: \
signs, banners, booth and company names, room numbers, screens that show a name. Leave \
out text on moving things (clothes, laptops, phones).

- on_stairs: true when the camera itself is inside a stairwell: on the steps, on a landing \
between flights, or on the floor of the stairwell just inside its door, with steps and a \
handrail close by. A staircase seen from a corridor through a door, or a door with a \
stairwell sign on it, is false.

Report only what is visible in this frame. People, bags, laptops and other things that \
move are not landmarks. A frame of a plain wall or a blurred frame has an empty list. \
Never invent a sign or a name.\
"""


class Sighting(BaseModel):
    kind: Kind
    label: str
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: Literal["sure", "unsure"]
    hazard: HazardName


class FrameReading(BaseModel):
    sightings: list[Sighting] = Field(default_factory=list)
    caption: str = ""
    texts: list[str] = Field(default_factory=list)
    on_stairs: bool = False


class Check(BaseModel):
    """Whether one image shows the thing asked for, and where."""

    present: bool
    x0: float
    y0: float
    x1: float
    y1: float


class Checks(BaseModel):
    checks: list[Check]


ShapeT = TypeVar("ShapeT", bound=BaseModel)

CHECK_SYSTEM = """\
You check frames from a walk through an indoor venue for one thing a visitor asked for. \
For each image say whether that thing is really visible in it. "present" is true only \
when you can see it; something similar, or a place where it might be, is false. When it \
is present, x0, y0, x1, y1 are a tight box around it as fractions of the image (x from \
the left edge, y from the top edge). When it is not, set all four to 0.\
"""


def image_block(jpeg: bytes) -> dict:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.standard_b64encode(jpeg).decode("ascii"),
        },
    }


class Verifier(Protocol):
    def check(self, query: str, jpegs: Sequence[bytes]) -> list[Check] | None: ...


class Spotter(Protocol):
    name: str

    def spot(self, jpeg: bytes) -> FrameReading: ...


class ClaudeSpotter:
    """Reads one keyframe per request with Claude and structured output."""

    def __init__(self, model: str | None = None) -> None:
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=4)
        self.model = model or os.environ.get("CLAUDE_MODEL") or "claude-opus-5-5"
        self.name = self.model

    def _ask(self, system: str, content: list[dict], shape: type[ShapeT]) -> ShapeT | None:
        """One structured request. None when Claude gave no usable answer: the caller skips."""
        anthropic = self.anthropic
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=4000,
                system=system,
                output_config={"effort": "low"},
                output_format=shape,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=[{"role": "user", "content": content}],  # ty: ignore[invalid-argument-type]
            )
        except anthropic.RateLimitError:
            log.warning("rate limited after retries, request skipped")
            return None
        except anthropic.APIStatusError as error:
            if error.status_code in (401, 403):
                raise
            log.warning("Claude answered %s, skipped: %s", error.status_code, error.message)
            return None
        except anthropic.APIConnectionError:
            log.warning("no connection to Claude, request skipped")
            return None

        if response.stop_reason != "end_turn" or response.parsed_output is None:
            log.warning("no answer from Claude (stop reason %s)", response.stop_reason)
            return None
        return response.parsed_output

    def spot(self, jpeg: bytes) -> FrameReading:
        reading = self._ask(
            SYSTEM,
            [image_block(jpeg), {"type": "text", "text": "Read this frame."}],
            FrameReading,
        )
        return reading or FrameReading()

    def check(self, query: str, jpegs: Sequence[bytes]) -> list[Check] | None:
        """Does each image show `query`? One answer per image, in order; None when unknown."""
        content: list[dict] = []
        for number, jpeg in enumerate(jpegs, start=1):
            content += [{"type": "text", "text": f"Image {number}:"}, image_block(jpeg)]
        content.append(
            {
                "type": "text",
                "text": f"A visitor asks to be guided to: {query}\n"
                f"Answer for each of the {len(jpegs)} images, in order.",
            }
        )
        answer = self._ask(CHECK_SYSTEM, content, Checks)
        if answer is None or len(answer.checks) != len(jpegs):
            return None
        return answer.checks


@dataclass
class Observation:
    """One sighting, tied to its keyframe and lifted into the floor frame when possible."""

    keyframe: int
    sighting: Sighting
    position: np.ndarray | None


@dataclass
class Landmark:
    kind: str
    label: str
    position: np.ndarray | None
    keyframe: int
    signs: list[str]
    sure: bool
    observations: list[Observation] = field(default_factory=list)
    place_id: str | None = None


def lift(
    box: tuple[float, float, float, float],
    position: np.ndarray,
    rotation: np.ndarray,
    focal: tuple[float, float],
    cloud: np.ndarray,
    max_range: float = 15.0,
) -> np.ndarray | None:
    """The floor-frame point a box looks at, from the cloud points that project into it.

    `box` is x0, y0, x1, y1 as fractions of the frame, x from the left and y from the top.
    `rotation` is camera-to-floor (OpenCV camera axes), `focal` is fx / width, fy / height.
    A box also covers what lies behind the thing, so the depth at the nearest quarter of the
    box area picks the surface, and the answer is the median of the points near that depth.
    """
    near = cloud[np.linalg.norm(cloud - position, axis=1) < max_range]
    camera = (near - position) @ rotation
    ahead = camera[:, 2] > 0.3
    near, camera = near[ahead], camera[ahead]
    u = focal[0] * camera[:, 0] / camera[:, 2] + 0.5
    v = focal[1] * camera[:, 1] / camera[:, 2] + 0.5
    x0, y0, x1, y1 = box
    shrink_x = 0.15 * (x1 - x0)
    shrink_y = 0.15 * (y1 - y0)
    inside = (u > x0 + shrink_x) & (u < x1 - shrink_x) & (v > y0 + shrink_y) & (v < y1 - shrink_y)
    if int(inside.sum()) < 8:
        return None
    depth = camera[inside, 2]
    # A voxel-filtered cloud has the same point density on every surface, so a far wall puts
    # more points in the box than a near door. Weighting by 1 / depth^2 turns point counts
    # back into the share of the box that each surface fills.
    order = np.argsort(depth)
    share = np.cumsum(1.0 / depth[order] ** 2)
    surface = depth[order][np.searchsorted(share, 0.25 * share[-1])]
    close = np.abs(depth - surface) < 0.15 * surface + 0.1
    return np.median(near[inside][close], axis=0)


def load_focals(map_dir: Path) -> dict[int, tuple[float, float]]:
    """Normalised focal lengths per keyframe id, from the cameras.json the pipeline writes."""
    cameras_file = map_dir / "cameras.json"
    if not cameras_file.exists():
        return {}
    return {
        int(camera["id"]): (float(camera["fx"]), float(camera["fy"]))
        for camera in json.loads(cameras_file.read_text())["keyframes"]
    }


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def merge(
    observations: Sequence[Observation], radius_m: float = 2.0, levels: Levels | None = None
) -> list[Landmark]:
    """Group sightings of the same thing: same kind and within `radius_m` on the floor.

    A sighting that could not be lifted joins a group of its kind that was seen within
    three keyframes of it and carries the same label.
    """
    groups: list[list[Observation]] = []
    ordered = sorted(observations, key=lambda o: (o.sighting.confidence != "sure", o.keyframe))
    for observation in ordered:
        home: list[Observation] | None = None
        for group in groups:
            if group[0].sighting.kind != observation.sighting.kind:
                continue
            if levels is not None and (
                levels.level[group[0].keyframe] != levels.level[observation.keyframe]
            ):
                continue
            placed = [o.position for o in group if o.position is not None]
            if observation.position is not None and placed:
                centre = np.median(np.stack(placed), axis=0)
                if np.linalg.norm((centre - observation.position)[:2]) < radius_m:
                    home = group
                    break
            elif any(
                abs(o.keyframe - observation.keyframe) <= 3
                and normalise(o.sighting.label) == normalise(observation.sighting.label)
                for o in group
            ):
                home = group
                break
        if home is None:
            groups.append([observation])
        else:
            home.append(observation)

    landmarks: list[Landmark] = []
    for group in groups:
        sure = [o for o in group if o.sighting.confidence == "sure"]
        if not sure and len(group) < 2:
            continue
        voters = sure or group
        named = Counter(o.sighting.label.strip() for o in voters if o.sighting.label.strip())
        placed = [o.position for o in group if o.position is not None]
        signs = list(
            dict.fromkeys(o.sighting.text.strip() for o in group if o.sighting.text.strip())
        )
        kind = group[0].sighting.kind
        anchor = int(np.median([o.keyframe for o in group]))
        if levels is not None:
            anchor = min(group, key=lambda o: abs(o.keyframe - anchor)).keyframe
        landmarks.append(
            Landmark(
                kind=kind,
                label=(named.most_common(1)[0][0] if named else DEFAULT_LABEL.get(kind, kind))[:40],
                position=np.median(np.stack(placed), axis=0) if placed else None,
                keyframe=anchor,
                signs=signs,
                sure=bool(sure),
                observations=group,
            )
        )
    return landmarks


def fuse_landmarks(landmarks: Sequence[Landmark], levels: Levels) -> list[Landmark]:
    """Keep the most-seen destination at each nearby, same-storey anchor.

    Stairs have one representative per nearest landing regardless of distance.
    Neither the input landmarks nor their evidence lists are mutated.
    """
    fused: list[Landmark] = []
    for landmark in sorted(landmarks, key=lambda item: -len(item.observations)):
        home = None
        anchor = landmark.keyframe
        for kept in fused:
            if landmark.kind not in DESTINATION_KINDS or kept.kind != landmark.kind:
                continue
            if levels.level[anchor] != levels.level[kept.keyframe]:
                continue
            if landmark.kind == "stairs":
                home = kept
                break
            if levels.on_stairs[anchor] or levels.on_stairs[kept.keyframe]:
                continue
            close = (
                np.linalg.norm((landmark.position - kept.position)[:2]) <= 4.0
                if landmark.position is not None and kept.position is not None
                else abs(anchor - kept.keyframe) <= 6
            )
            if close:
                home = kept
                break
        if home is None:
            fused.append(
                replace(
                    landmark, observations=list(landmark.observations), signs=list(landmark.signs)
                )
            )
        else:
            home.observations.extend(landmark.observations)
            home.signs = list(dict.fromkeys([*home.signs, *landmark.signs]))
            home.sure = home.sure or landmark.sure
    return fused


def slug(text: str) -> str:
    return "-".join(normalise(text).split()) or "place"


def nearest_keyframe(position: np.ndarray, keyframe_positions: np.ndarray) -> int:
    """The keyframe to stand at for a thing at `position`: nearest on the floor, same level.

    A keyframe is a camera about 1.5 m above its floor, and the thing is somewhere between
    that floor and the ceiling. Keyframes whose floor is not the thing's floor (another
    storey, the next flight of stairs) are passed over while any on its level exist.
    """
    flat = np.linalg.norm(keyframe_positions[:, :2] - position[:2], axis=1)
    above_floor = position[2] - (keyframe_positions[:, 2] - 1.5)
    same_level = (above_floor > -0.5) & (above_floor < 2.7)
    return int(np.argmin(np.where(same_level, flat, flat + 1000.0)))


def stairs_zone(
    read: Sequence[int], on_stairs: Sequence[int], count: int, spread: int = 2, bridge: int = 3
) -> list[int]:
    """The keyframes in a stairwell, from the frames a vision model judged.

    `on_stairs` are the keyframes where the camera stood in the stairwell, out of `count`
    keyframes in all. The pass reads about one keyframe a metre, so each yes also covers
    the `spread` keyframes before and after it, and gaps of up to `bridge` keyframes
    between covered stretches are closed. A zone that is a little too wide costs a missing
    shortcut; one that is too narrow lets a route fall through the floor.

    The map's own heights are no help here: identical flights fold onto each other in the
    reconstruction, and a stair flight came out 0.4 m high. `read` is kept for the record.
    """
    del read
    zone: set[int] = set()
    for index in on_stairs:
        zone.update(range(max(index - spread, 0), min(index + spread, count - 1) + 1))
    for first, second in itertools.pairwise(sorted(zone)):
        if 1 < second - first <= bridge + 1:
            zone.update(range(first, second))
    return sorted(zone)


def best_view(landmark: Landmark, levels: Levels | None = None) -> int:
    """The keyframe that saw the landmark largest. On a multi-storey map, not one on the stairs
    while a sighting from a landing exists."""
    views = [o for o in landmark.observations if o.sighting.confidence == "sure"]
    views = views or list(landmark.observations)
    if levels is not None:
        views = [o for o in views if not levels.on_stairs[o.keyframe]] or views
    if not views:
        return landmark.keyframe

    def area(observation: Observation) -> float:
        box = observation.sighting
        return max(box.x1 - box.x0, 0.0) * max(box.y1 - box.y0, 0.0)

    return max(views, key=area).keyframe


def to_places(
    landmarks: Sequence[Landmark], keyframe_positions: np.ndarray, levels: Levels | None = None
) -> tuple[list[Place], list[HazardMark]]:
    """Landmarks to contract `places` and `hazards`. Sets `keyframe` and `place_id` on each."""
    places: list[Place] = []
    marks: dict[tuple[str, int], HazardMark] = {}
    used: Counter[str] = Counter()
    labels: Counter[str] = Counter()
    for landmark in landmarks:
        # Arrive where the thing was seen best, facing it: the keyframe in which its box was
        # largest, among the sure sightings when there are any. The keyframe nearest to its
        # position on the map is often a step past it, looking somewhere else.
        landmark.keyframe = best_view(landmark, levels)
        for observation in landmark.observations:
            hazard = observation.sighting.hazard
            if hazard != "none":
                # One mark per stretch of about two metres, not one per frame that saw it.
                marks.setdefault(
                    (hazard, landmark.keyframe // 4),
                    {"hazard": hazard, "keyframe": landmark.keyframe},
                )
        if landmark.kind not in DESTINATION_KINDS:
            continue
        label = landmark.label
        suffix = ""
        if levels is not None and len(levels.heights) > 1:
            suffix = f", {levels.name(int(levels.level[landmark.keyframe]))}"
            label = f"{label[: 40 - len(suffix)]}{suffix}"
        labels[label] += 1
        if labels[label] > 1:
            number = f" {labels[label]}"
            label = (
                f"{label[:37]} {labels[label]}"
                if levels is None
                else f"{landmark.label[: 40 - len(number) - len(suffix)]}{number}{suffix}"
            )
        base = slug(label)
        used[base] += 1
        landmark.place_id = base if used[base] == 1 else f"{base}-{used[base]}"
        if levels is not None:
            taken = {place["id"] for place in places}
            while landmark.place_id in taken:
                used[base] += 1
                landmark.place_id = f"{base}-{used[base]}"
        places.append(
            {
                "hazards": ["stairs"] if landmark.kind == "stairs" else [],
                "id": landmark.place_id,
                "keyframe": landmark.keyframe,
                "label": label,
                "signs": landmark.signs,
            }
        )
    if levels is not None:
        for index in range(len(levels.heights)):
            name = levels.name(index)
            frames = sorted(
                keyframe
                for keyframe, texts in levels.texts_by_keyframe.items()
                if levels.level[keyframe] == index
                and not levels.on_stairs[keyframe]
                and name in {text.strip() for text in texts}
                and re.fullmatch(r"[A-Z]?\d{1,2}", name)
            )
            if not frames:
                continue
            base = f"level-{slug(name)}"
            identifier = base
            taken = {place["id"] for place in places}
            number = 1
            while identifier in taken:
                number += 1
                identifier = f"{base}-{number}"
            places.append(
                {
                    "id": identifier,
                    "label": f"Level {name}",
                    "keyframe": frames[len(frames) // 2],
                    "signs": [name],
                    "hazards": [],
                }
            )
    return places, list(marks.values())


def choose_keyframes(positions: np.ndarray, headings: np.ndarray, stride_m: float) -> list[int]:
    """Keyframes to read: one each `stride_m` of walking, and each turn of 30 degrees."""
    chosen = [0]
    for index in range(1, len(positions)):
        last = chosen[-1]
        delta = headings[index] - headings[last]
        turn = abs(float(np.arctan2(np.sin(delta), np.cos(delta))))
        if np.linalg.norm(
            (positions[index] - positions[last])[:2]
        ) >= stride_m or turn >= np.radians(30):
            chosen.append(index)
    return chosen


def annotate(
    map_dir: Path,
    spotter: Spotter,
    stride_m: float = 1.0,
    workers: int = 6,
    write: bool = True,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """Read the keyframes of a map, write landmarks.json and the places and hazards of map.json."""
    venue = load_map(map_dir)
    keyframes = venue["keyframes"]
    positions = np.array([k["position"] for k in keyframes], dtype=np.float64)
    headings = np.array([k["heading"] for k in keyframes], dtype=np.float64)

    focal = load_focals(map_dir)
    cloud = read_ply(map_dir / venue["cloud"]["file"])[0].astype(np.float64)

    images = {
        index: map_dir / image
        for index in choose_keyframes(positions, headings, stride_m)
        if (image := keyframes[index]["image"]) is not None
    }
    chosen = list(images)
    done = 0

    def read(index: int) -> FrameReading:
        nonlocal done
        reading = spotter.spot(images[index].read_bytes())
        done += 1
        if on_progress:
            on_progress(done, len(chosen))
        return reading

    with ThreadPoolExecutor(max_workers=workers) as pool:
        readings = list(pool.map(read, chosen))

    observations: list[Observation] = []
    for index, reading in zip(chosen, readings, strict=True):
        rotation = quaternion_to_rotation(np.array(keyframes[index]["rotation"]))
        for sighting in reading.sightings:
            box = (sighting.x0, sighting.y0, sighting.x1, sighting.y1)
            where = lift(box, positions[index], rotation, focal.get(index, DEFAULT_FOCAL), cloud)
            observations.append(Observation(index, sighting, where))

    levels = assign_levels(positions[:, 2])
    levels.texts_by_keyframe = {
        index: reading.texts for index, reading in zip(chosen, readings, strict=True)
    }
    levels.names = name_levels(levels, levels.texts_by_keyframe)
    landmarks = fuse_landmarks(merge(observations, levels=levels), levels)
    places, hazards = to_places(landmarks, positions, levels)
    # Every keyframe on a staircase gets its mark: guidance reads them as "follow the stairs".
    on_stairs = [
        index for index, reading in zip(chosen, readings, strict=True) if reading.on_stairs
    ]
    marked = {mark["keyframe"] for mark in hazards if mark["hazard"] == "stairs"}
    hazards += [
        {"hazard": "stairs", "keyframe": index}
        for index in stairs_zone(chosen, on_stairs, len(keyframes))
        if index not in marked
    ]

    record = {
        "version": 1,
        "mapId": venue["id"],
        "spotter": spotter.name,
        "keyframesRead": len(chosen),
        "proposedPlaceIds": [place["id"] for place in places],
        "levels": [
            {
                "index": index,
                "name": levels.name(index),
                "height": height,
                "keyframes": np.flatnonzero(levels.level == index).tolist(),
            }
            for index, height in enumerate(levels.heights)
        ],
        "frames": [
            {
                "keyframe": index,
                "level": int(levels.level[index]),
                "caption": reading.caption.strip(),
                "texts": reading.texts,
                "onStairs": reading.on_stairs,
            }
            for index, reading in zip(chosen, readings, strict=True)
        ],
        "landmarks": [
            {
                "kind": landmark.kind,
                "label": landmark.label,
                "position": None
                if landmark.position is None
                else [round(float(v), 3) for v in landmark.position],
                "keyframe": landmark.keyframe,
                "level": int(levels.level[landmark.keyframe]),
                "placeId": landmark.place_id,
                "signs": landmark.signs,
                "sure": landmark.sure,
                "seen": [
                    {
                        "keyframe": o.keyframe,
                        "box": [o.sighting.x0, o.sighting.y0, o.sighting.x1, o.sighting.y1],
                        "confidence": o.sighting.confidence,
                    }
                    for o in landmark.observations
                ],
            }
            for landmark in landmarks
        ],
    }

    if write:
        # Places a person added by hand stay: only the ones a previous run proposed are replaced.
        previous = map_dir / "landmarks.json"
        prior = json.loads(previous.read_text()) if previous.exists() else {}
        proposed = set(
            prior.get("proposedPlaceIds", [item["placeId"] for item in prior.get("landmarks", [])])
        )
        kept = [place for place in venue["places"] if place["id"] not in proposed]
        taken = {place["id"] for place in kept}
        record["proposedPlaceIds"] = [place["id"] for place in places if place["id"] not in taken]
        venue["places"] = kept + [place for place in places if place["id"] not in taken]
        venue["hazards"] = hazards
        problems = validate_map(venue)
        if problems:
            raise ValueError("The annotated map breaks the contract:\n  " + "\n  ".join(problems))
        (map_dir / "map.json").write_text(json.dumps(venue, separators=(",", ":")))
        previous.write_text(json.dumps(record, indent=1))
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m luotsi_world.semantics", description=__doc__)
    parser.add_argument("map_dir", type=Path)
    parser.add_argument("--stride-m", type=float, default=1.0)
    parser.add_argument("--model", default=None)
    parser.add_argument("--dry-run", action="store_true", help="print the landmarks, write nothing")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    record = annotate(
        args.map_dir,
        ClaudeSpotter(args.model),
        stride_m=args.stride_m,
        write=not args.dry_run,
        on_progress=lambda done, total: print(
            f"\rread {done}/{total} keyframes", end="", file=sys.stderr
        ),
    )
    print(file=sys.stderr)
    for landmark in record["landmarks"]:
        where = (
            "no position"
            if landmark["position"] is None
            else "at {:.1f}, {:.1f}".format(*landmark["position"][:2])
        )
        tag = landmark["placeId"] or "-"
        print(
            f"{landmark['kind']:10} {landmark['label']:28} {where:18} keyframe {landmark['keyframe']:3}  seen {len(landmark['seen'])}  place {tag}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
