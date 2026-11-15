#!/usr/bin/env bash
# One-time setup of the GPU environment for luotsi_world on chili. Run it in a Slurm job:
#   cj run -n luotsi-setup -c 4 -m 8G -t 60m -- bash luotsi/py/chili/setup.sh
# Everything large lives under $LUOTSI_HOME on the HDD, not in the home directory.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
LUOTSI_HOME="${LUOTSI_HOME:-/bulk/shared/luotsi}"
DA3="$LUOTSI_HOME/Depth-Anything-3"
export UV_CACHE_DIR="$LUOTSI_HOME/.uv-cache"
export HF_HOME="$LUOTSI_HOME/hf"
export TORCH_HOME="$LUOTSI_HOME/torch-hub"
mkdir -p "$LUOTSI_HOME" && cd "$LUOTSI_HOME"

[ -d "$DA3" ] || git clone --recursive https://github.com/ByteDance-Seed/Depth-Anything-3.git "$DA3"

[ -d venv ] || uv venv -q venv --python 3.11
. venv/bin/activate
# RTX 5090 needs the CUDA 12.8 wheels.
uv pip install -q torch torchvision xformers --index-url https://download.pytorch.org/whl/cu128
uv pip install -q -e "$DA3"
uv pip install -q faiss-cpu pandas prettytable einops safetensors numba pypose pyyaml \
  transformers sentencepiece protobuf anthropic pydantic \
  scikit-learn pytorch-lightning pytorch-metric-learning rich addict \
  fastapi uvicorn python-multipart httpx jsonschema pytest

W="$DA3/da3_streaming/weights"
mkdir -p "$W"
fetch() { [ -s "$2" ] || curl -L --fail --retry 3 -o "$2.part" "$1" && { [ -s "$2" ] || mv "$2.part" "$2"; }; }
fetch https://github.com/serizba/salad/releases/download/v1.0.0/dino_salad.ckpt "$W/dino_salad.ckpt"
BASE=https://huggingface.co/depth-anything/DA3NESTED-GIANT-LARGE-1.1/resolve/main
fetch "$BASE/config.json" "$W/config.json"
fetch "$BASE/model.safetensors" "$W/model.safetensors"

python - <<'PY'
import torch, xformers, faiss, depth_anything_3
print("torch", torch.__version__, "cuda", torch.version.cuda, "xformers", xformers.__version__)
# The DINOv2 backbone that SALAD (loop closure) and our localizer use.
torch.hub.load("facebookresearch/dinov2", "dinov2_vitb14")
print("ok")
PY
ls -la "$W"; du -sh "$LUOTSI_HOME"/* 2>/dev/null
. /usr/local/share/cj/lib.sh 2>/dev/null && cj_mem_report || true
