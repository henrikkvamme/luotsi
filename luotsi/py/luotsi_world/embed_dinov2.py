"""DINOv2 global descriptors for place recognition (needs torch; runs on the GPU box).

One vector per image: the class token and the mean of the patch tokens of DINOv2 ViT-B/14,
each L2-normalised, concatenated and normalised again. The class token carries what the
place is, the patch mean carries its layout, and the pair is steadier under the head
motion of glasses than either alone.
"""

from __future__ import annotations

import os

import cv2
import numpy as np

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class DinoV2Embedder:
    name = "dinov2"

    def __init__(self, model: str = "dinov2_vitb14", side: int = 322, batch: int = 32) -> None:
        try:
            import torch
        except ImportError as error:
            raise RuntimeError(
                "The dinov2 embedder needs torch. Use the GPU environment from chili/setup.sh, or --embedder tiny."
            ) from error

        # xFormers has no float32 attention kernel for the newest GPUs (RTX 50 series); DINOv2
        # reads this variable at import and then uses PyTorch attention.
        os.environ.setdefault("XFORMERS_DISABLED", "1")
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = torch.hub.load("facebookresearch/dinov2", model).to(self.device).eval()
        self.side = side - side % 14
        self.batch = batch

    def _tensor(self, image: np.ndarray):
        resized = cv2.resize(image, (self.side, self.side), interpolation=cv2.INTER_AREA)
        scaled = (resized.astype(np.float32) / 255.0 - MEAN) / STD
        return self.torch.from_numpy(scaled.transpose(2, 0, 1))

    def embed(self, images: list[np.ndarray]) -> np.ndarray:
        torch = self.torch
        out: list[np.ndarray] = []
        with torch.inference_mode():
            for start in range(0, len(images), self.batch):
                tensors = [self._tensor(image) for image in images[start : start + self.batch]]
                tokens = self.model.forward_features(torch.stack(tensors).to(self.device))
                cls = torch.nn.functional.normalize(tokens["x_norm_clstoken"], dim=1)
                patches = torch.nn.functional.normalize(
                    tokens["x_norm_patchtokens"].mean(dim=1), dim=1
                )
                both = torch.nn.functional.normalize(torch.cat([cls, patches], dim=1), dim=1)
                out.append(both.float().cpu().numpy())
        if not out:
            return np.zeros((0, 2 * self.model.embed_dim), dtype=np.float32)
        return np.concatenate(out).astype(np.float32)
