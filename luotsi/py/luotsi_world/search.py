"""Find anything in the venue by name: "fire extinguisher", "coffee machine", "red sofa".

The landmark pass (`semantics.py`) names the places a venue is expected to have. This is
the open end: each keyframe and a grid of crops of it get a vector from an image-text
model, a spoken request gets a vector from the same model, and the best matching crops
say which keyframe saw the thing and where in the frame. The crop is lifted into the
floor frame through the point cloud, so the answer is a position on the map and the
keyframe to walk to.

The index is `search.npz` in the map directory. It needs the GPU box once, at build time;
a query needs one text embedding.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import cv2
import numpy as np

from luotsi_world.keyframes import quaternion_to_rotation
from luotsi_world.mapdir import load_map
from luotsi_world.ply import read_ply
from luotsi_world.semantics import DEFAULT_FOCAL, Verifier, lift, load_focals, nearest_keyframe

Box = tuple[float, float, float, float]


def crop_boxes() -> list[Box]:
    """The whole frame, a 2 x 2 grid of 60 % crops and a 3 x 3 grid of 40 % crops."""
    boxes: list[Box] = [(0.0, 0.0, 1.0, 1.0)]
    for count, size in ((2, 0.6), (3, 0.4)):
        starts = np.linspace(0.0, 1.0 - size, count)
        boxes += [
            (float(x), float(y), float(x + size), float(y + size)) for y in starts for x in starts
        ]
    return boxes


class TextImageEmbedder(Protocol):
    name: str

    def embed_images(self, images: list[np.ndarray]) -> np.ndarray: ...

    def embed_text(self, texts: list[str]) -> np.ndarray: ...


class SigLip2Embedder:
    """SigLIP 2 (needs torch and transformers; runs on the GPU box)."""

    def __init__(self, model: str = "google/siglip2-so400m-patch16-384", batch: int = 32) -> None:
        try:
            import torch
            from transformers import AutoModel, AutoProcessor
        except ImportError as error:
            raise RuntimeError(
                "The siglip2 search embedder needs torch and transformers (chili/setup.sh)."
            ) from error

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = AutoModel.from_pretrained(model).to(self.device).eval()
        self.processor = AutoProcessor.from_pretrained(model)
        self.batch = batch
        self.name = model

    def _unit(self, features: object) -> np.ndarray:
        # Newer transformers return a model output, older ones the pooled tensor itself.
        pooled = getattr(features, "pooler_output", features)
        unit = self.torch.nn.functional.normalize(pooled.float(), dim=-1)  # ty: ignore[missing-attribute]
        return unit.cpu().numpy().astype(np.float32)

    def embed_images(self, images: list[np.ndarray]) -> np.ndarray:
        out: list[np.ndarray] = []
        with self.torch.inference_mode():
            for start in range(0, len(images), self.batch):
                inputs = self.processor(
                    images=images[start : start + self.batch], return_tensors="pt"
                ).to(self.device)
                out.append(self._unit(self.model.get_image_features(**inputs)))
        return np.concatenate(out)

    def embed_text(self, texts: list[str]) -> np.ndarray:
        with self.torch.inference_mode():
            # SigLIP 2 was trained on lowercase text padded to 64 tokens.
            inputs = self.processor(
                text=[text.lower() for text in texts],
                padding="max_length",
                max_length=64,
                truncation=True,
                return_tensors="pt",
            ).to(self.device)
            return self._unit(self.model.get_text_features(**inputs))


FILLER = frozenset(
    [
        *[
            "a",
            "an",
            "the",
            "to",
            "of",
            "at",
            "in",
            "on",
            "for",
            "my",
            "me",
            "i",
            "is",
            "are",
            "where",
            "find",
            "take",
            "show",
            "go",
            "get",
        ],
        *["near", "nearest", "please", "can", "you"],
    ]
)

GENERIC = frozenset(["booth", "stand", "table", "desk", "sign", "room", "area"])
"""Words a visitor adds to a name ("the Valio booth") that the sign itself rarely prints."""


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9\u00c0-\u024f]+", text.lower())


FOUND_SCORE = 0.11
"""SigLIP 2 score above which a hit is worth walking to. On the test room, things that
were there scored 0.13 to 0.18 and things that were not stayed under 0.10."""


def make_search_embedder(name: str) -> TextImageEmbedder:
    if name == "siglip2":
        return SigLip2Embedder()
    raise ValueError(f"Unknown search embedder: {name}")


def build_search_index(map_dir: Path, embedder: TextImageEmbedder) -> int:
    """Embed every keyframe image and its crops; write search.npz. Returns the row count."""
    venue = load_map(map_dir)
    boxes = crop_boxes()
    rows: list[np.ndarray] = []
    owner: list[int] = []
    which: list[int] = []
    for keyframe in venue["keyframes"]:
        if keyframe["image"] is None:
            continue
        image = cv2.imread(str(map_dir / keyframe["image"]), cv2.IMREAD_COLOR)
        if image is None:
            continue
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        crops = [
            rgb[int(y0 * height) : int(y1 * height), int(x0 * width) : int(x1 * width)]
            for x0, y0, x1, y1 in boxes
        ]
        rows.append(embedder.embed_images(crops))
        owner += [int(keyframe["id"])] * len(boxes)
        which += list(range(len(boxes)))
    if not rows:
        raise ValueError(f"{map_dir} has no keyframe images to index")
    np.savez_compressed(
        map_dir / "search.npz",
        embeddings=np.concatenate(rows).astype(np.float16),
        keyframe=np.array(owner, dtype=np.int32),
        box=np.array([boxes[index] for index in which], dtype=np.float32),
        embedder=np.array(embedder.name),
    )
    return len(owner)


@dataclass
class Hit:
    query: str
    score: float
    seen_from: int
    """The keyframe whose image shows it best."""
    box: Box
    position: list[float] | None
    """Floor-frame metres, or None when the cloud has no points behind the box."""
    keyframe: int
    """The keyframe to walk to: the nearest one to `position`, else `seen_from`."""
    how: Literal["look", "text", "caption"] = "look"
    """look: the image matched. text: printed text matched. caption: the description matched."""
    verified: bool = False
    """True when a vision model looked at the frame and confirmed the thing is there."""
    caption: str = ""

    def as_dict(self) -> dict:
        return {
            "query": self.query,
            "score": round(self.score, 4),
            "seenFrom": self.seen_from,
            "box": [round(v, 3) for v in self.box],
            "position": self.position,
            "keyframe": self.keyframe,
            "how": self.how,
            "verified": self.verified,
            "caption": self.caption,
        }


class VenueSearch:
    """Text queries against the search index of one map."""

    def __init__(self, map_dir: Path, embedder: TextImageEmbedder) -> None:
        with np.load(map_dir / "search.npz") as index:
            if str(index["embedder"]) != embedder.name:
                raise ValueError(
                    f"search.npz was built with {index['embedder']}, not {embedder.name}: rebuild it"
                )
            self.embeddings = index["embeddings"].astype(np.float32)
            self.keyframe = index["keyframe"]
            self.box = index["box"]
        self.embedder = embedder
        venue = load_map(map_dir)
        self.keyframes = venue["keyframes"]
        self.positions = np.array([k["position"] for k in self.keyframes], dtype=np.float64)
        self.focal = load_focals(map_dir)
        self.cloud = read_ply(map_dir / venue["cloud"]["file"])[0].astype(np.float64)
        self.map_dir = map_dir
        # Captions and printed text per keyframe, when the landmark pass has run.
        landmarks = map_dir / "landmarks.json"
        frames = json.loads(landmarks.read_text()).get("frames", []) if landmarks.exists() else []
        self.captions: dict[int, str] = {int(f["keyframe"]): f["caption"] for f in frames}
        self.texts: dict[int, list[str]] = {int(f["keyframe"]): f["texts"] for f in frames}

    def find_text(self, query: str, top: int = 3) -> list[Hit]:
        """Keyframes whose printed text, or else whose caption, holds the words of `query`.

        "Take me to Valio" should find the banner that says Valio even when nobody listed
        it as a place. A hit needs every content word of the query; printed text counts
        fully and a caption match a little less, and neighbouring keyframes that show the
        same text give one hit, the middle one. Printed text needs only the name ("Valio" for
        "the Valio booth"); a caption must hold every word, "booth" included.
        """
        words = [word for word in tokens(query) if word not in FILLER]
        names = [word for word in words if word not in GENERIC]
        if not names:
            return []
        scored: list[tuple[float, int, Literal["text", "caption"]]] = []
        for keyframe in sorted(self.captions):
            printed = " ".join(tokens(" ".join(self.texts.get(keyframe, []))))
            described = " ".join(tokens(self.captions[keyframe]))
            if all(word in printed for word in names):
                scored.append((1.0, keyframe, "text"))
            elif all(word in printed or word in described for word in words):
                scored.append((0.7, keyframe, "caption"))
        hits: list[Hit] = []
        for score, how in ((1.0, "text"), (0.7, "caption")):
            run: list[int] = []
            members = [keyframe for value, keyframe, _ in scored if value == score]
            for keyframe in [*members, None]:
                if keyframe is not None and (not run or keyframe - run[-1] <= 3):
                    run.append(keyframe)
                    continue
                if run:
                    middle = run[len(run) // 2]
                    hits.append(
                        Hit(
                            query=query,
                            score=score,
                            seen_from=middle,
                            box=(0.0, 0.0, 1.0, 1.0),
                            position=None,
                            keyframe=middle,
                            how=how,
                            caption=self.captions.get(middle, ""),
                        )
                    )
                run = [] if keyframe is None else [keyframe]
        return hits[:top]

    def answer(self, query: str, top: int = 3, verifier: Verifier | None = None) -> list[Hit]:
        """Text matches first, then what the images show, checked by `verifier` when given."""
        hits = self.find_text(query, top)
        if len(hits) < top:
            looked = self.find(query, top if verifier is None else max(top, 4))
            if verifier is not None and looked:
                looked = self.verify(query, looked, verifier)
            taken = {hit.keyframe for hit in hits}
            hits += [hit for hit in looked if hit.keyframe not in taken]
        return hits[:top]

    def verify(self, query: str, hits: list[Hit], verifier: Verifier) -> list[Hit]:
        """Keep the hits a vision model confirms, with its tight box placed on the map.

        When the model cannot be reached the hits come back as they were, unverified.
        """
        jpegs = [
            (self.map_dir / str(self.keyframes[hit.seen_from]["image"])).read_bytes()
            for hit in hits
        ]
        try:
            checks = verifier.check(query, jpegs)
        except Exception:
            # No credentials or no network on this host: search still answers, unverified.
            checks = None
        if checks is None:
            return hits
        confirmed: list[Hit] = []
        for hit, check in zip(hits, checks, strict=True):
            if not check.present:
                continue
            box: Box = (check.x0, check.y0, check.x1, check.y1)
            source = hit.seen_from
            where = lift(
                box,
                self.positions[source],
                quaternion_to_rotation(np.array(self.keyframes[source]["rotation"])),
                self.focal.get(source, DEFAULT_FOCAL),
                self.cloud,
            )
            hit.box = box
            hit.verified = True
            if where is not None:
                hit.position = [round(float(v), 3) for v in where]
                hit.keyframe = nearest_keyframe(where, self.positions)
            confirmed.append(hit)
        return confirmed

    def find(self, query: str, top: int = 3, apart_m: float = 2.0) -> list[Hit]:
        """The `top` best places for `query`, at least `apart_m` from each other.

        A whole-frame match says only that the thing is somewhere in view, so a crop of the
        same keyframe that scores nearly as well is preferred: it says where.
        """
        text = self.embedder.embed_text([f"This is a photo of {query}."])[0]
        scores = self.embeddings @ text
        whole = (self.box[:, 2] - self.box[:, 0]) > 0.99
        ranked = np.argsort(-(scores - 0.01 * whole))
        hits: list[Hit] = []
        seen: set[int] = set()
        for row in ranked:
            if len(hits) >= top:
                break
            source = int(self.keyframe[row])
            if source in seen:
                continue
            seen.add(source)
            box: Box = tuple(float(v) for v in self.box[row])  # ty: ignore[invalid-assignment]
            rotation = quaternion_to_rotation(np.array(self.keyframes[source]["rotation"]))
            where = lift(
                box,
                self.positions[source],
                rotation,
                self.focal.get(source, DEFAULT_FOCAL),
                self.cloud,
            )
            if where is not None and any(
                hit.position is not None
                and np.linalg.norm(np.array(hit.position[:2]) - where[:2]) < apart_m
                for hit in hits
            ):
                continue
            if where is None and any(abs(hit.seen_from - source) <= 4 for hit in hits):
                continue
            hits.append(
                Hit(
                    query=query,
                    score=float(scores[row]),
                    seen_from=source,
                    box=box,
                    position=None if where is None else [round(float(v), 3) for v in where],
                    keyframe=source if where is None else nearest_keyframe(where, self.positions),
                    caption=self.captions.get(source, ""),
                )
            )
        return hits
