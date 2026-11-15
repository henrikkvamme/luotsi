"""Image retrieval descriptors. Images are RGB uint8; descriptors are unit float32 rows."""

from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from .mapdir import load_map


class Embedder(Protocol):
    name: str

    def embed(self, images: list[np.ndarray]) -> np.ndarray: ...


class TinyEmbedder:
    name = "tiny"

    def embed(self, images: list[np.ndarray]) -> np.ndarray:
        """Concatenate a grey thumbnail and RGB histogram, mean-centre and L2-normalise."""
        result = np.empty((len(images), 320), dtype=np.float32)
        for i, image in enumerate(images):
            grey = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            thumb = (
                cv2.resize(grey, (16, 16), interpolation=cv2.INTER_AREA).ravel().astype(np.float32)
                / 255
            )
            hist = (
                cv2.calcHist([image], [0, 1, 2], None, [4, 4, 4], [0, 256, 0, 256, 0, 256])
                .ravel()
                .astype(np.float32)
            )
            hist /= max(float(hist.sum()), 1.0)
            descriptor = np.r_[thumb, hist]
            descriptor -= descriptor.mean()
            norm = np.linalg.norm(descriptor)
            if norm < 1e-12:
                descriptor[0] = 1
                norm = 1
            result[i] = descriptor / norm
        return result


def make_embedder(name: str) -> Embedder:
    """Load optional GPU descriptors lazily; tiny never imports torch."""
    if name == "tiny":
        return TinyEmbedder()
    if name == "dinov2":
        try:
            from .embed_dinov2 import DinoV2Embedder
        except ImportError as error:
            raise RuntimeError(
                "dinov2 requires the optional embed_dinov2 backend and torch; use tiny on CPU"
            ) from error
        return DinoV2Embedder()
    if name == "salad":
        from .embed_salad import SaladEmbedder

        return SaladEmbedder()
    raise ValueError(f"Unknown embedder: {name}")


def read_rgb(path: Path) -> np.ndarray:
    """Read a colour image as RGB uint8."""
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"Cannot read image {path}")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def build_index(map_dir: Path, embedder: Embedder) -> None:
    """Embed map keyframe images in id order and persist the descriptor name."""
    data = load_map(map_dir)
    images: list[np.ndarray] = []
    for keyframe in data["keyframes"]:
        if keyframe["image"] is None:
            raise ValueError("Indexing requires keyframe images")
        images.append(read_rgb(map_dir / keyframe["image"]))
    embeddings = embedder.embed(images)
    np.savez(map_dir / "index.npz", embeddings=embeddings, embedder=np.asarray(embedder.name))


def load_index(map_dir: Path) -> tuple[np.ndarray, str]:
    """Load descriptor rows and the embedder name, without pickle."""
    with np.load(map_dir / "index.npz", allow_pickle=False) as data:
        return data["embeddings"].copy(), str(data["embedder"].item())
