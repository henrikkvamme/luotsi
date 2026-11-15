"""Text search, verified search and the object inventory, with stand-ins for the models."""

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from luotsi_world.embed import TinyEmbedder
from luotsi_world.objects import (
    Detection,
    build_inventory,
    load_objects,
    merge_objects,
    nearest_objects,
)
from luotsi_world.pipeline import build_map
from luotsi_world.recon.synthetic import SyntheticBackend
from luotsi_world.search import VenueSearch, build_search_index
from luotsi_world.semantics import Check
from tests.test_search import ColourEmbedder


@pytest.fixture
def venue_map(tmp_path: Path, frames: Path) -> Path:
    out = tmp_path / "map"
    build_map(
        frames,
        out,
        "synth",
        "Synthetic",
        SyntheticBackend(),
        tmp_path / "work",
        embedder=TinyEmbedder(),
    )
    read = [
        {
            "keyframe": 4,
            "caption": "A corridor with a red sofa on the left.",
            "texts": ["VALIO", "Oddlygood"],
        },
        {"keyframe": 5, "caption": "A booth with a green banner.", "texts": ["Valio — Booth 12"]},
        {"keyframe": 30, "caption": "Glass doors under an exit sign.", "texts": ["EXIT", "Ulos"]},
    ]
    (out / "landmarks.json").write_text(json.dumps({"landmarks": [], "frames": read}))
    build_search_index(out, ColourEmbedder())
    return out


def test_printed_text_beats_captions_and_neighbours_merge(venue_map: Path):
    search = VenueSearch(venue_map, ColourEmbedder())
    valio = search.find_text("take me to the Valio booth")
    assert [(hit.keyframe, hit.how) for hit in valio] == [(5, "text")]
    sofa = search.find_text("the red sofa")
    assert [(hit.keyframe, hit.how) for hit in sofa] == [(4, "caption")]
    assert search.find_text("the black booth") == []
    assert [hit.keyframe for hit in search.find_text("the green banner booth")] == [5]
    assert search.find_text("where is the") == []
    assert search.find_text("sauna") == []


class OnlySecond:
    """A verifier that confirms the second image only, with a small box."""

    def check(self, query: str, jpegs: Sequence[bytes]) -> list[Check] | None:
        return [
            Check(present=number == 1, x0=0.4, y0=0.4, x1=0.6, y1=0.6)
            for number in range(len(jpegs))
        ]


class Broken:
    def check(self, query: str, jpegs: Sequence[bytes]) -> list[Check] | None:
        raise RuntimeError("no credentials")


def test_verification_keeps_confirmed_hits_and_survives_a_broken_verifier(venue_map: Path):
    search = VenueSearch(venue_map, ColourEmbedder())
    looked = search.find("something red", top=3)
    assert len(looked) >= 2
    second = looked[1].seen_from
    kept = search.verify("something red", list(looked), OnlySecond())
    assert [hit.seen_from for hit in kept] == [second]
    assert kept[0].verified and kept[0].box == (0.4, 0.4, 0.6, 0.6)
    unverified = search.verify("something red", search.find("something red", top=2), Broken())
    assert len(unverified) == 2 and not any(hit.verified for hit in unverified)


def test_answer_puts_text_hits_first(venue_map: Path):
    hits = VenueSearch(venue_map, ColourEmbedder()).answer("exit doors", top=3)
    assert hits[0].how in ("text", "caption") and hits[0].keyframe == 30
    assert all(hit.keyframe != 30 for hit in hits[1:])


class OneChair:
    name = "one-chair"

    def detect(self, image: np.ndarray, labels: Sequence[str]) -> list[Detection]:
        return [Detection("chair", 0.6, (0.35, 0.45, 0.65, 0.95))]


def test_merge_objects_by_label_and_distance():
    here = np.array([1.0, 1.0, 0.4])
    seen = [
        (0, Detection("chair", 0.5, (0, 0, 1, 1)), here),
        (1, Detection("chair", 0.8, (0, 0, 1, 1)), here + 0.2),
        (2, Detection("chair", 0.4, (0, 0, 1, 1)), here + 3.0),
        (3, Detection("table", 0.7, (0, 0, 1, 1)), here + 0.1),
    ]
    objects = merge_objects(seen)
    assert sorted((item["label"], item["seen"]) for item in objects) == [
        ("chair", 1),
        ("chair", 2),
        ("table", 1),
    ]
    assert next(item for item in objects if item["seen"] == 2)["seenFrom"] == 1


def test_inventory_is_written_and_queried(venue_map: Path):
    objects = build_inventory(venue_map, OneChair(), min_seen=1)
    assert objects and all(item["label"] == "chair" for item in objects)
    assert load_objects(venue_map) == objects
    near = nearest_objects(objects, "chairs", [2.0, 2.0])
    assert near[0]["metres"] <= near[-1]["metres"]
    assert nearest_objects(objects, "piano", [2.0, 2.0]) == []
