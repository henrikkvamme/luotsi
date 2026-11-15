"""JSON contract shapes; positions are floor-frame metres and headings are radians."""

from typing import Literal, NotRequired, TypedDict

Hazard = Literal["stairs", "door", "step", "narrow passage"]
WeightedEdge = TypedDict("WeightedEdge", {"from": int, "to": int, "metres": float})


class Edge(WeightedEdge):
    kind: Literal["walk", "crossing", "manual"]


class Keyframe(TypedDict):
    id: int
    position: list[float]
    rotation: list[float]
    heading: float
    t: float
    image: str | None


class Place(TypedDict):
    id: str
    label: str
    keyframe: int
    hazards: list[Hazard]
    signs: list[str]


class HazardMark(TypedDict):
    hazard: Hazard
    keyframe: int


class Bounds(TypedDict):
    min: list[float]
    max: list[float]


class Cloud(TypedDict):
    file: str
    points: int
    transform: NotRequired[list[float]]


class Source(TypedDict):
    device: str
    reconstruction: str
    walk: str


class VenueMap(TypedDict):
    version: int
    id: str
    name: str
    createdAt: str
    source: Source
    bounds: Bounds
    cloud: Cloud
    keyframes: list[Keyframe]
    edges: list[Edge]
    places: list[Place]
    hazards: list[HazardMark]


class Fix(TypedDict):
    mapId: str
    keyframe: int
    similarity: float
    heading: float | None
    t: float


JobState = Literal["queued", "running", "done", "failed"]


class Job(TypedDict):
    id: str
    mapId: str
    state: JobState
    stage: str
    progress: float
    error: str | None
    log: list[str]
