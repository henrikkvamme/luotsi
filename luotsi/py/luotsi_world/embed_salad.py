"""SALAD place descriptors (needs torch and the Depth Anything 3 checkout on the GPU box).

SALAD is DINOv2 with an aggregation head trained for visual place recognition: telling
whether two photos show the same place under another viewpoint, light or crowd. That is
the localizer's exact question, where plain DINOv2 features answer "do these look alike".
DA3-Streaming ships the model and its weights for loop closure, so this reuses both.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import cv2
import numpy as np

from luotsi_world.recon.da3_streaming import DEFAULT_DA3_DIR

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class SaladEmbedder:
    name = "salad"

    def __init__(self, side: int = 336, batch: int = 32) -> None:
        streaming = Path(os.environ.get("LUOTSI_DA3_DIR", DEFAULT_DA3_DIR)) / "da3_streaming"
        weights = streaming / "weights" / "dino_salad.ckpt"
        if not weights.exists():
            raise RuntimeError(f"No SALAD weights at {weights}. Run chili/setup.sh.")
        # xFormers has no float32 attention kernel for the RTX 50 series; DINOv2 reads this.
        os.environ.setdefault("XFORMERS_DISABLED", "1")
        try:
            import torch

            sys.path.insert(0, str(streaming))
            from loop_utils.loop_detector import VPRModel
        except ImportError as error:
            raise RuntimeError(
                "The salad embedder needs the GPU environment (chili/setup.sh)."
            ) from error

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        model = VPRModel(
            backbone_arch="dinov2_vitb14",
            backbone_config={"num_trainable_blocks": 4, "return_token": True, "norm_layer": True},
            agg_arch="SALAD",
            agg_config={
                "num_channels": 768,
                "num_clusters": 64,
                "cluster_dim": 128,
                "token_dim": 256,
            },
        )
        model.load_state_dict(torch.load(weights, map_location="cpu"))
        self.model = model.to(self.device).eval()
        self.side = side - side % 14
        self.batch = batch

    def _tensor(self, image: np.ndarray):
        resized = cv2.resize(image, (self.side, self.side), interpolation=cv2.INTER_LINEAR)
        scaled = (resized.astype(np.float32) / 255.0 - MEAN) / STD
        return self.torch.from_numpy(scaled.transpose(2, 0, 1))

    def embed(self, images: list[np.ndarray]) -> np.ndarray:
        torch = self.torch
        out: list[np.ndarray] = []
        with torch.inference_mode():
            for start in range(0, len(images), self.batch):
                tensors = [self._tensor(image) for image in images[start : start + self.batch]]
                features = self.model(torch.stack(tensors).to(self.device))
                unit = torch.nn.functional.normalize(features.float(), dim=1)
                out.append(unit.cpu().numpy())
        if not out:
            return np.zeros((0, 8448), dtype=np.float32)
        return np.concatenate(out).astype(np.float32)
