# Source this in a job on chili: the GPU environment that chili/setup.sh made.
export PATH="$HOME/.local/bin:$PATH"
export LUOTSI_HOME="${LUOTSI_HOME:-/bulk/shared/luotsi}"
export LUOTSI_DA3_DIR="$LUOTSI_HOME/Depth-Anything-3"
export HF_HOME="$LUOTSI_HOME/hf"
export TORCH_HOME="$LUOTSI_HOME/torch-hub"
# xFormers attention has no float32 kernel for the RTX 5090 (capability 12.0); DINOv2 then
# falls back to PyTorch attention. Without this the DINOv2 embedder and SALAD loop closure fail.
export XFORMERS_DISABLED=1
export NUMBA_CACHE_DIR="$LUOTSI_HOME/.numba-cache"
# shellcheck disable=SC1091
. "$LUOTSI_HOME/venv/bin/activate"
PY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$PY_DIR${PYTHONPATH:+:$PYTHONPATH}"
