"""Depth Anything 3 streaming as a reconstruction backend.

DA3-Streaming (ByteDance, built on VGGT-Long) runs the nested giant model on overlapping
chunks of frames, aligns the chunks with Sim(3) and closes loops with SALAD retrieval. The
nested model predicts metric depth, so the result is in metres without a scale reference.

It runs as a subprocess in the DA3 checkout, so the 7 GB model leaves the GPU when a build
ends. `chili/setup.sh` makes the environment this file expects:

    LUOTSI_DA3_DIR     the Depth-Anything-3 checkout   (default /bulk/shared/luotsi/Depth-Anything-3)
    LUOTSI_DA3_PYTHON  the Python that has torch and DA3 (default: this interpreter)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from luotsi_world.recon.base import Reconstruction

DEFAULT_DA3_DIR = "/bulk/shared/luotsi/Depth-Anything-3"

CONFIG = """\
Weights:
  DA3: '{weights}/model.safetensors'
  DA3_CONFIG: '{weights}/config.json'
  SALAD: '{weights}/dino_salad.ckpt'

Model:
  chunk_size: {chunk_size}
  overlap: {overlap}
  loop_chunk_size: 20
  loop_enable: {loop}
  useDBoW: False
  delete_temp_files: True
  align_lib: 'torch'
  align_method: 'sim3'
  scale_compute_method: 'auto'
  align_type: 'dense'
  ref_view_strategy: 'saddle_balanced'
  ref_view_strategy_loop: 'saddle_balanced'
  depth_threshold: {max_depth}
  save_depth_conf_result: True
  save_debug_info: False
  Sparse_Align:
    keypoint_select: 'orb'
    keypoint_num: 5000
  IRLS:
    delta: 0.1
    max_iters: 5
    tol: 1e-9
  Pointcloud_Save:
    sample_ratio: 0.015
    conf_threshold_coef: 0.75

Loop:
  SALAD:
    image_size: [336, 336]
    batch_size: 32
    similarity_threshold: 0.85
    top_k: 5
    use_nms: True
    nms_threshold: 25
  SIM3_Optimizer:
    lang_version: 'python'
    max_iterations: 30
    lambda_init: 1e-6
"""


def read_poses(path: Path) -> np.ndarray:
    """camera_poses.txt: one row-major 4x4 camera-to-world matrix per line."""
    rows = [line.split() for line in path.read_text().splitlines() if line.strip()]
    return np.array(rows, dtype=np.float64).reshape(-1, 4, 4)


def backproject(
    depth: np.ndarray,
    conf: np.ndarray,
    image: np.ndarray,
    intrinsics: np.ndarray,
    c2w: np.ndarray,
    *,
    stride: int,
    max_depth: float,
    conf_quantile: float,
    edge_ratio: float,
) -> tuple[np.ndarray, np.ndarray]:
    """One frame's depth map to world points and colours.

    Keeps every `stride`-th pixel that is confident, nearer than `max_depth`, and not on a
    depth edge (where a pixel mixes a near and a far surface and floats between them).
    """
    step = np.maximum(
        np.abs(np.diff(depth, axis=0, prepend=depth[:1])),
        np.abs(np.diff(depth, axis=1, prepend=depth[:, :1])),
    )
    keep = (
        np.isfinite(depth)
        & (depth > 0.05)
        & (depth < max_depth)
        & (conf >= np.quantile(conf, conf_quantile))
        & (step < edge_ratio * depth)
    )
    grid = np.zeros_like(keep)
    grid[stride // 2 :: stride, stride // 2 :: stride] = True
    v, u = np.nonzero(keep & grid)
    z = depth[v, u].astype(np.float64)
    fx, fy, cx, cy = intrinsics[0, 0], intrinsics[1, 1], intrinsics[0, 2], intrinsics[1, 2]
    camera = np.stack([(u - cx) / fx * z, (v - cy) / fy * z, z], axis=1)
    world = camera @ c2w[:3, :3].T + c2w[:3, 3]
    return world.astype(np.float32), image[v, u].astype(np.uint8)


def run_in_process(
    streaming: Path, images: Path, config: Path, out: Path, model: Any, log: Path
) -> None:
    """Run DA3-Streaming's own class in this process on a model that is already loaded.

    Its constructor builds and loads the model itself, so for the length of the call the
    two names it uses for that are pointed at the loaded one. Its code expects to run from
    its own directory.
    """
    import contextlib

    if str(streaming) not in sys.path:
        sys.path.insert(0, str(streaming))
    here = Path.cwd()
    os.chdir(streaming)
    try:
        import da3_streaming as upstream

        original = (upstream.DepthAnything3, upstream.load_file)
        upstream.DepthAnything3 = lambda **_config: model
        upstream.load_file = lambda _path: {}
        try:
            out.mkdir(parents=True, exist_ok=True)
            with log.open("a") as sink, contextlib.redirect_stdout(sink):
                runner = upstream.DA3_Streaming(
                    str(images), str(out), upstream.load_config(str(config))
                )
                runner.run()
                runner.close()
        finally:
            upstream.DepthAnything3, upstream.load_file = original
    finally:
        os.chdir(here)


@dataclass
class Da3StreamingBackend:
    name: str = "da3-streaming"
    chunk_size: int = 60
    overlap: int = 30
    loop: bool = field(default_factory=lambda: os.environ.get("LUOTSI_DA3_LOOP", "1") != "0")
    """Loop closure. Turn it off (LUOTSI_DA3_LOOP=0) for a stairwell: flights that look the same
    are taken for one place and the storeys fold onto each other."""
    max_depth: float = 12.0
    stride: int = 4
    conf_quantile: float = 0.25
    edge_ratio: float = 0.04
    da3_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("LUOTSI_DA3_DIR", DEFAULT_DA3_DIR))
    )
    python: str = field(default_factory=lambda: os.environ.get("LUOTSI_DA3_PYTHON", sys.executable))
    shared_model: Callable[[], Any] | None = None
    """Gives an already loaded DepthAnything3 model to run in this process, or None."""

    def run_subprocess(
        self, streaming: Path, images: Path, config: Path, out: Path, log: Path
    ) -> None:
        with log.open("a") as sink:
            done = subprocess.run(
                [
                    self.python,
                    "da3_streaming.py",
                    "--image_dir",
                    str(images),
                    "--config",
                    str(config),
                    "--output_dir",
                    str(out),
                ],
                cwd=streaming,
                stdout=sink,
                stderr=subprocess.STDOUT,
                check=False,
            )
        if done.returncode != 0:
            tail = "\n".join(log.read_text(errors="replace").splitlines()[-25:])
            raise RuntimeError(f"da3_streaming failed ({done.returncode}), see {log}:\n{tail}")

    def reconstruct(
        self, frame_paths: list[Path], frame_times: np.ndarray, work_dir: Path
    ) -> Reconstruction:
        streaming = self.da3_dir / "da3_streaming"
        if not (streaming / "da3_streaming.py").exists():
            raise RuntimeError(
                f"No Depth Anything 3 checkout at {self.da3_dir}. Run chili/setup.sh, or set LUOTSI_DA3_DIR."
            )

        work_dir = work_dir.resolve()
        images = work_dir / "da3_images"
        out = work_dir / "da3_out"
        for stale in (images, out):
            shutil.rmtree(stale, ignore_errors=True)
        images.mkdir(parents=True)
        # DA3 sorts the directory by name, so the names carry the walk order.
        for index, path in enumerate(frame_paths):
            suffix = ".png" if path.suffix.lower() == ".png" else ".jpg"
            (images / f"{index:06d}{suffix}").symlink_to(path.resolve())

        n = len(frame_paths)
        if n < 8:
            raise RuntimeError(f"A walk needs at least 8 frames, got {n}")
        # DA3-Streaming writes its per-frame results only while it aligns a pair of chunks,
        # so a short walk is split in two overlapping chunks instead of one.
        chunk = self.chunk_size if n > self.chunk_size else (2 * n + 2) // 3
        config = work_dir / "da3_config.yaml"
        config.write_text(
            CONFIG.format(
                weights=streaming / "weights",
                chunk_size=chunk,
                overlap=min(self.overlap, max(1, chunk // 2)),
                loop=self.loop and n > 2 * self.chunk_size,
                max_depth=self.max_depth,
            )
        )

        log = work_dir / "da3.log"
        ran = False
        if self.shared_model is not None:
            # The service already holds the model for pose refinement: use it, and skip the
            # half minute it takes to load 7 GB again. Any trouble falls back to the subprocess.
            try:
                run_in_process(streaming, images, config, out, self.shared_model(), log)
                ran = True
            except Exception as error:
                with log.open("a") as sink:
                    sink.write(f"\nin-process run failed, starting a subprocess: {error!r}\n")
                shutil.rmtree(out, ignore_errors=True)
        if not ran:
            self.run_subprocess(streaming, images, config, out, log)

        c2w = read_poses(out / "camera_poses.txt")
        if len(c2w) != n:
            raise RuntimeError(f"DA3 returned {len(c2w)} poses for {n} frames, see {log}")

        intrinsics = np.zeros((n, 3, 3))
        points: list[np.ndarray] = []
        colors: list[np.ndarray] = []
        frames: list[np.ndarray] = []
        for index in range(n):
            with np.load(out / "results_output" / f"frame_{index}.npz") as data:
                # DA3 has already multiplied this depth by its chunk's Sim(3) scale.
                depth = data["depth"].astype(np.float32)
                intrinsics[index] = data["intrinsics"]
                world, rgb = backproject(
                    depth,
                    data["conf"],
                    data["image"],
                    intrinsics[index],
                    c2w[index],
                    stride=self.stride,
                    max_depth=self.max_depth,
                    conf_quantile=self.conf_quantile,
                    edge_ratio=self.edge_ratio,
                )
            points.append(world)
            colors.append(rgb)
            frames.append(np.full(len(world), index, dtype=np.int32))

        shutil.rmtree(out / "results_output", ignore_errors=True)

        return Reconstruction(
            name=self.name,
            frame_paths=list(frame_paths),
            frame_times=np.asarray(frame_times, dtype=np.float64),
            c2w=c2w,
            intrinsics=intrinsics,
            points=np.concatenate(points),
            colors=np.concatenate(colors),
            point_frame=np.concatenate(frames),
            metric=True,
        )
