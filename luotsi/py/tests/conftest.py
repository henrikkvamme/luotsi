from pathlib import Path

import numpy as np
import pytest

from luotsi_world.recon.base import Reconstruction
from luotsi_world.recon.synthetic import SyntheticBackend, make_synthetic_frames


@pytest.fixture(scope="session")
def frames(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("frames")
    make_synthetic_frames(path)
    return path


@pytest.fixture(scope="session")
def recon(frames: Path, tmp_path_factory: pytest.TempPathFactory) -> Reconstruction:
    return SyntheticBackend().reconstruct(
        sorted(frames.glob("*.jpg")), np.arange(160) / 3, tmp_path_factory.mktemp("recon")
    )
